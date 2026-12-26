from __future__ import annotations

import os
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

from core.models import MonitorInfo, UserPreferences
from core.settings_store import load_preferences, save_preferences
from ui.animator import (
    AnimationEngine,
    ease_in_out_cubic,
    ease_out_back_subtle,
    ease_out_cubic,
    ease_out_fluent,
    lerp_color,
)
from ui.fluent_render import (
    _render_circle_stdlib,
    _render_rounded_corners_stdlib,
    _render_rounded_rect_stdlib,
    clear_cache,
    render_circle,
    render_rounded_corners,
    render_rounded_rect,
)
from ui.theme import (
    DARK_PALETTE,
    LIGHT_PALETTE,
    apply_window_icon,
    contrast_ratio,
    get_asset_path,
    interpolate_palette,
    resolve_palette,
)


def _sample_monitor() -> MonitorInfo:
    return MonitorInfo(
        device_name=r"\\.\DISPLAY1",
        friendly_name="AOC 24G2",
        pnp_device_id=r"DISPLAY\AOC2402\5&1234",
        adapter_name="NVIDIA GeForce RTX 3060",
        is_nvidia_gpu=True,
        is_primary=True,
        native_width=1920,
        native_height=1080,
        current_width=1920,
        current_height=1080,
        current_hz=144,
        max_safe_hz=144,
    )


class UIRedesignTests(unittest.TestCase):
    def test_wcag_aa_contrast_both_themes(self) -> None:
        for pal in (DARK_PALETTE, LIGHT_PALETTE):
            with self.subTest(mode=pal.mode):
                self.assertGreaterEqual(contrast_ratio(pal.text_primary, pal.bg_content), 4.5)
                self.assertGreaterEqual(contrast_ratio(pal.text_primary, pal.card_bg), 4.5)
                self.assertGreaterEqual(contrast_ratio(pal.text_secondary, pal.card_bg), 4.5)
                self.assertGreaterEqual(contrast_ratio(pal.text_secondary, pal.bg_content), 4.5)
                self.assertGreaterEqual(contrast_ratio(pal.text_on_accent, pal.accent), 4.5)
                self.assertGreaterEqual(contrast_ratio(pal.text_on_danger, pal.danger_bg), 4.5)
                self.assertGreaterEqual(contrast_ratio(pal.success_fg, pal.success_bg), 4.5)
                self.assertGreaterEqual(contrast_ratio(pal.warning_fg, pal.warning_bg), 4.5)
                self.assertGreaterEqual(contrast_ratio(pal.error_fg, pal.error_bg), 4.5)

    def test_preferences_theme_and_animations_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {"LOCALAPPDATA": tmp}):
                prefs = UserPreferences(theme_mode="light", animations_enabled=False)
                save_preferences(prefs)
                loaded = load_preferences()
                self.assertEqual(loaded.theme_mode, "light")
                self.assertFalse(loaded.animations_enabled)

                fallback = UserPreferences.from_dict({"theme_mode": "neon_purple", "animations_enabled": 1})
                self.assertEqual(fallback.theme_mode, "system")
                self.assertTrue(fallback.animations_enabled)

    def test_resolve_and_interpolate_palette(self) -> None:
        self.assertEqual(resolve_palette("light"), LIGHT_PALETTE)
        self.assertEqual(resolve_palette("dark"), DARK_PALETTE)
        mid = interpolate_palette(DARK_PALETTE, LIGHT_PALETTE, 0.5)
        self.assertNotEqual(mid.bg_mica, DARK_PALETTE.bg_mica)
        self.assertNotEqual(mid.bg_mica, LIGHT_PALETTE.bg_mica)
        self.assertEqual(interpolate_palette(DARK_PALETTE, LIGHT_PALETTE, 0.0), DARK_PALETTE)
        self.assertEqual(interpolate_palette(DARK_PALETTE, LIGHT_PALETTE, 1.0), LIGHT_PALETTE)

    def test_easing_lerp_and_animator_reduced_motion(self) -> None:
        for fn in (ease_out_fluent, ease_out_cubic, ease_in_out_cubic, ease_out_back_subtle):
            self.assertAlmostEqual(fn(0.0), 0.0, places=5)
            self.assertAlmostEqual(fn(1.0), 1.0, places=5)
        self.assertEqual(lerp_color("#000000", "#FFFFFF", 0.0), "#000000")
        self.assertEqual(lerp_color("#000000", "#FFFFFF", 1.0), "#FFFFFF")
        self.assertEqual(lerp_color("#000000", "#FFFFFF", 0.5), "#808080")

        root = tk.Tk()
        root.withdraw()
        try:
            eng = AnimationEngine(root, enabled=False)
            seen = []
            done = []
            eng.animate("k", 200, seen.append, on_complete=lambda: done.append(True))
            self.assertEqual(seen, [1.0])
            self.assertEqual(done, [True])

            eng.set_enabled(True)
            vals = []
            eng.animate("cancel_test", 400, vals.append)
            self.assertTrue(eng.is_running("cancel_test"))
            eng.cancel("cancel_test")
            self.assertFalse(eng.is_running("cancel_test"))
            eng.shutdown()
        finally:
            root.destroy()

    def test_fluent_render_pil_and_stdlib_fallback(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            img1 = render_rounded_rect(64, 32, 6, "#2B2B2B", "#363636", "#242424", master=root)
            self.assertEqual(img1.width(), 64)
            self.assertEqual(img1.height(), 32)
            # Cache hit returns identical object
            img1b = render_rounded_rect(64, 32, 6, "#2B2B2B", "#363636", "#242424", master=root)
            self.assertIs(img1, img1b)

            img_c = render_circle(24, "#60CDFF", "#005FB8", "#2B2B2B", master=root)
            self.assertEqual(img_c.width(), 24)

            # Force pure-stdlib SDF PNG fallback
            fb_rect = _render_rounded_rect_stdlib(48, 24, 6, "#FFFFFF", "#CCCCCC", "#F3F3F3", 1.0, master=root)
            self.assertEqual(fb_rect.width(), 48)
            self.assertEqual(fb_rect.height(), 24)
            fb_circle = _render_circle_stdlib(18, "#005FB8", "", "#FFFFFF", 0.0, master=root)
            self.assertEqual(fb_circle.width(), 18)

            clear_cache(root)
        finally:
            root.destroy()

    def test_nine_slice_corners_and_card_resize_speed(self) -> None:
        import time

        from ui.fluent_render import _ROOT_CACHES
        from ui.widgets import FluentCard

        root = tk.Tk()
        root.withdraw()
        try:
            # PIL / default path
            c, nw, ne, sw, se = render_rounded_corners(6, "#2B2B2B", "#363636", "#242424", 1.0, master=root)
            self.assertEqual(c, 7)
            for img in (nw, ne, sw, se):
                self.assertEqual(img.width(), c)
                self.assertEqual(img.height(), c)
            # Cache hit returns exact same tuple
            res2 = render_rounded_corners(6, "#2B2B2B", "#363636", "#242424", 1.0, master=root)
            self.assertIs(nw, res2[1])

            # Pure stdlib fallback path
            cs, snw, sne, ssw, sse = _render_rounded_corners_stdlib(6, "#FFFFFF", "#D6D6D6", "#F3F3F3", 1.0, master=root)
            self.assertEqual(cs, 7)
            for img in (snw, sne, ssw, sse):
                self.assertEqual(img.width(), cs)
                self.assertEqual(img.height(), cs)

            # 100 consecutive card resizes must allocate zero new cache entries and be very fast
            card = FluentCard(root, DARK_PALETTE, radius=6, padx=16, pady=12, bg_outer=DARK_PALETTE.bg_content)
            card.pack(fill="both", expand=True)
            cache_before = len(_ROOT_CACHES.get(root, {}))
            t0 = time.perf_counter()
            for i in range(100):
                card._update_bg_geometry(600 + i * 3, 120 + (i % 20))
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            cache_after = len(_ROOT_CACHES.get(root, {}))

            self.assertEqual(cache_before, cache_after)
            self.assertLess(elapsed_ms, 150.0, f"100 card resizes took {elapsed_ms:.1f}ms")
            clear_cache(root)
        finally:
            root.destroy()

    def test_app_multipage_themes_and_interactions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with (
                patch.dict(os.environ, {"LOCALAPPDATA": tmp}),
                patch("ui.app.enumerate_monitors", return_value=[_sample_monitor()]),
                patch("ui.app.find_valorant_profiles", return_value=[]),
                patch("ui.app.has_pending_recovery", return_value=False),
                patch("ui.app.GlobalPanicHotkey"),
            ):
                from ui.app import TrueStretchedApp

                app = TrueStretchedApp()
                try:
                    app.update_idletasks()
                    # Disable animations for deterministic synchronous transitions in test
                    app.animator.set_enabled(False)

                    # Navigate across all 6 pages
                    for page_key in ("home", "display", "pipeline", "valorant", "logs", "appearance"):
                        app._navigate_to(page_key, animate=False)
                        app.update_idletasks()
                        self.assertEqual(app._current_page, page_key)

                    # Theme switching: light -> dark -> system
                    app.set_theme_mode("light", animate=False)
                    self.assertEqual(app.palette.mode, "light")
                    app.set_theme_mode("dark", animate=False)
                    self.assertEqual(app.palette.mode, "dark")
                    app.set_theme_mode("system", animate=False)
                    self.assertEqual(app.prefs.theme_mode, "system")

                    # Compact nav pane toggle
                    self.assertTrue(app._nav.is_expanded)
                    app._nav.set_expanded(False, animate=False)
                    self.assertFalse(app._nav.is_expanded)
                    app._nav.set_expanded(True, animate=False)
                    self.assertTrue(app._nav.is_expanded)

                    # Expander toggle on home page
                    self.assertFalse(app._home_pipeline_exp.is_expanded)
                    app._home_pipeline_exp.set_expanded(True, animate=False)
                    self.assertTrue(app._home_pipeline_exp.is_expanded)
                    app._home_pipeline_exp.set_expanded(False, animate=False)
                    self.assertFalse(app._home_pipeline_exp.is_expanded)

                    # Step badges update both Home and Pipeline badges simultaneously
                    app._update_step_badge("win_res", "done", "OK")
                    self.assertGreaterEqual(len(app._step_badges["win_res"]), 2)

                    # Log filtering
                    app._log_entries.extend([
                        ("12:00:00", "INFO", "Info line", False),
                        ("12:00:01", "SUCCESS", "Success line", False),
                        ("12:00:02", "ERROR", "Error line", False),
                    ])
                    app._set_log_filter("ERROR")
                    txt = app._log_text.get("1.0", "end")
                    self.assertIn("Error line", txt)
                    self.assertNotIn("Success line", txt)
                    app._set_log_filter("ALL")
                    txt_all = app._log_text.get("1.0", "end")
                    self.assertIn("Success line", txt_all)
                    self.assertIn("Error line", txt_all)

                    # Preset save & active visual toggle
                    app.var_custom_w.set("1280")
                    app.var_custom_h.set("960")
                    app.var_target_hz.set(144)
                    app._save_custom_preset()
                    self.assertTrue(any(p.width == 1280 and p.height == 960 for p in app.presets))
                    app._set_active_visual(True)
                    app._set_active_visual(False)
                finally:
                    app._watcher.stop()
                    app.logger.close()
                    app.destroy()

    def test_app_icon_assets_and_window_binding(self) -> None:
        for fname in ("app_icon.ico", "app_icon.png", "app_icon_64.png", "app_icon_24.png"):
            path = get_asset_path(fname)
            self.assertTrue(path.exists(), f"Missing asset: {path}")
            self.assertGreater(path.stat().st_size, 0, f"Empty asset: {path}")

        root = tk.Tk()
        root.withdraw()
        try:
            apply_window_icon(root, apply_default=True)
            photo = getattr(root, "_app_icon_photo", None)
            self.assertIsNotNone(photo)
            self.assertEqual(photo.width(), 64)
            self.assertEqual(photo.height(), 64)
        finally:
            root.destroy()

    def test_fluent_dropdown_api_and_popup(self) -> None:
        from ui.theme import resolve_fonts
        from ui.widgets import FluentDropdown

        root = tk.Tk()
        root.geometry("600x400")
        try:
            fonts = resolve_fonts(root)
            anim = AnimationEngine(root, enabled=False)
            var = tk.StringVar()
            selected_events = []
            dd = FluentDropdown(
                root,
                DARK_PALETTE,
                fonts,
                anim,
                textvariable=var,
                values=["Alpha", "Beta", "Gamma"],
                width=220,
                on_select=lambda: selected_events.append(var.get()),
            )
            dd.pack(padx=20, pady=20)
            root.update()

            dd["values"] = ["Monitor 1", "Monitor 2", "Monitor 3"]
            self.assertEqual(dd["values"], ("Monitor 1", "Monitor 2", "Monitor 3"))
            self.assertEqual(dd.current(), -1)
            dd.current(1)
            self.assertEqual(dd.current(), 1)
            self.assertEqual(dd.get(), "Monitor 2")
            self.assertEqual(var.get(), "Monitor 2")

            dd.set("Custom")
            self.assertEqual(dd.get(), "Custom")
            self.assertEqual(dd.current(), -1)

            dd.toggle_popup()
            self.assertIsNotNone(dd._popup)
            root.update_idletasks()
            dd._choose_index(2)
            self.assertIsNone(dd._popup)
            self.assertEqual(dd.get(), "Monitor 3")
            self.assertEqual(selected_events, ["Monitor 3"])

            dd.apply_theme(LIGHT_PALETTE)
            dd.close_popup()
            anim.shutdown()
        finally:
            root.destroy()

    def test_status_footer_two_lines(self) -> None:
        from ui.theme import resolve_fonts
        from ui.widgets import FluentStatusFooter

        root = tk.Tk()
        root.withdraw()
        try:
            fonts = resolve_fonts(root)
            anim = AnimationEngine(root, enabled=False)
            clicked = []
            footer = FluentStatusFooter(root, DARK_PALETTE, fonts, anim, on_open_logs=lambda: clicked.append(True))
            footer.pack(fill="x")
            footer.push_message("10:00:01", "INFO", "First message", flash=False)
            footer.push_message("10:00:02", "SUCCESS", "Second message", flash=True)
            self.assertIn("Second message", footer._text1.cget("text"))
            self.assertIn("First message", footer._text2.cget("text"))
            footer.push_message("10:00:03", "ERROR", "Third error", flash=True)
            self.assertIn("Third error", footer._text1.cget("text"))
            self.assertIn("Second message", footer._text2.cget("text"))

            footer.apply_theme(LIGHT_PALETTE)
            footer.set_messages([])
            self.assertIn("Sẵn sàng.", footer._text1.cget("text"))
            anim.shutdown()
        finally:
            root.destroy()

    def test_continuous_scroll_and_fast_nav_toggle(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            eng = AnimationEngine(root, enabled=True, frame_ms=10)
            ticks = []
            eng.animate_continuous("cont", lambda dt: (ticks.append(dt), len(ticks) < 3)[1])
            self.assertTrue(eng.is_running("cont"))
            eng.set_enabled(False)
            self.assertFalse(eng.is_running("cont"))
            self.assertGreaterEqual(len(ticks), 1)
            eng.shutdown()
        finally:
            root.destroy()

        with tempfile.TemporaryDirectory() as tmp:
            with (
                patch.dict(os.environ, {"LOCALAPPDATA": tmp}),
                patch("ui.app.enumerate_monitors", return_value=[_sample_monitor()]),
                patch("ui.app.find_valorant_profiles", return_value=[]),
                patch("ui.app.has_pending_recovery", return_value=False),
                patch("ui.app.GlobalPanicHotkey"),
            ):
                from ui.app import TrueStretchedApp

                app = TrueStretchedApp()
                try:
                    app.update()
                    self.assertTrue(hasattr(app, "_status_footer"))
                    self.assertEqual(app._parse_raw_log_line("2026-12-27 03:00:00 [SUCCESS] Done", "SUCCESS"), ("03:00:00", "SUCCESS", "Done"))
                    app._nav.set_expanded(False, animate=False)
                    self.assertFalse(app._nav.is_expanded)
                    app._nav.set_expanded(True, animate=False)
                    self.assertTrue(app._nav.is_expanded)
                finally:
                    app._watcher.stop()
                    app.logger.close()
                    app.destroy()


if __name__ == "__main__":
    unittest.main()
