from __future__ import annotations

import os
import queue
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Callable, Dict, List, Optional, Tuple

from core.admin import is_admin, relaunch_as_admin
from core.backup import has_pending_recovery, load_backup
from core.display_win32 import (
    enumerate_monitors,
    generate_stretched_presets,
    get_supported_refresh_rates,
)
from core.hotkey import GlobalPanicHotkey
from core.logger import AppLogger, get_logs_dir
from core.models import MonitorInfo, StepSettings, StretchPreset, UserPreferences, ValorantProfileInfo
from core.nvidia_api import NvidiaController
from core.orchestrator import TrueStretchedOrchestrator, ValorantWatcher
from core.settings_store import load_preferences, save_preferences
from core.valorant_config import find_valorant_profiles
from ui.animator import AnimationEngine, ease_out_fluent
from ui.fluent_render import clear_cache
from ui.theme import (
    ICONS,
    FontSet,
    ThemePalette,
    apply_window_dwm_theme,
    apply_window_icon,
    detect_windows_animations_enabled,
    interpolate_palette,
    resolve_fonts,
    resolve_palette,
    set_windows_app_id,
)
from ui.widgets import (
    FluentButton,
    FluentCard,
    FluentDropdown,
    FluentExpander,
    FluentInfoBar,
    FluentNavPane,
    FluentProgressBar,
    FluentScrollFrame,
    FluentSettingsCard,
    FluentStatusBadge,
    FluentStatusFooter,
    FluentThemePreviewCard,
    FluentToggleSwitch,
    NavItemSpec,
    ViewportPreviewCanvas,
)


STEP_DEFINITIONS: List[Tuple[str, str, str, str]] = [
    ("backup", "0. Lưu backup trạng thái gốc", "Chụp snapshot độ phân giải, Hz, driver & Valorant INI (bắt buộc).", "shield"),
    ("nvidia_res", "1. Tạo profile NVIDIA & giữ Hz an toàn", "Thêm custom resolution vào driver NVIDIA với timing CVT-RB.", "display"),
    ("nvidia_scale", "2. NVIDIA Scaling: Full-screen trên GPU", "Ép Windows CCD & NVIDIA phóng đầy màn hình không viền đen.", "bolt"),
    ("valorant_ini", "3. Chỉnh Valorant INI", "Cập nhật Display Mode, tắt Letterbox và đồng bộ độ phân giải.", "valorant"),
    ("win_res", "4. Đổi độ phân giải Windows & ổn định Hz", "Áp dụng mode mới và tự sửa nếu Windows tụt về 60Hz.", "settings"),
    ("mon_driver", "5. Tắt PnP Monitor Driver màn hình chọn", "Chỉ tắt đúng PnPDeviceID của màn hình mục tiêu để mở khóa stretched.", "display"),
    ("mouse_accel", "6. Chuột: Enhance pointer precision", "Áp dụng thiết lập gia tốc chuột và tự khôi phục khi tắt.", "mouse"),
]


class ConfirmRollbackDialog(tk.Toplevel):
    """WinUI 3 ContentDialog-style safety confirmation dialog with smooth countdown bar."""

    def __init__(
        self,
        parent: tk.Tk,
        palette: ThemePalette,
        fonts: FontSet,
        animator: AnimationEngine,
        timeout_seconds: int,
        res_label: str,
        on_keep: Callable[[], None],
        on_revert: Callable[[], None],
    ) -> None:
        super().__init__(parent)
        self.title("Xác nhận hiển thị an toàn")
        apply_window_icon(self, apply_default=False)
        self.configure(bg=palette.bg_mica)
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self._palette = palette
        self._fonts = fonts
        self._animator = animator
        self._total_s = float(max(5, int(timeout_seconds)))
        self._start_time = time.perf_counter()
        self._on_keep = on_keep
        self._on_revert = on_revert
        self._decided = False
        self._after_id: Optional[str] = None

        w, h = 448, 224
        px = parent.winfo_x() + max(0, (parent.winfo_width() - w) // 2)
        py = parent.winfo_y() + max(0, (parent.winfo_height() - h) // 2)
        self.geometry(f"{w}x{h}+{px}+{py}")

        card = FluentCard(self, palette, radius=8, padx=22, pady=18, bg_outer=palette.bg_mica, expand_body=True)
        card.pack(fill="both", expand=True, padx=10, pady=10)

        hdr = tk.Frame(card.body, bg=palette.card_bg)
        hdr.pack(fill="x")
        tk.Label(hdr, text=ICONS["warning"], font=fonts.icon_lg, fg=palette.warning_fg, bg=palette.card_bg).pack(side="left", padx=(0, 8))
        tk.Label(hdr, text="Kiểm tra tín hiệu màn hình", font=fonts.subtitle, fg=palette.text_primary, bg=palette.card_bg, anchor="w").pack(side="left")

        tk.Label(
            card.body,
            text=f"Đã chuyển sang {res_label}. Nếu màn hình hiển thị bình thường, hãy xác nhận để giữ cấu hình này.",
            font=fonts.body,
            fg=palette.text_secondary,
            bg=palette.card_bg,
            wraplength=380,
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(10, 12))

        self._progress = FluentProgressBar(card.body, palette, animator, height=4, bg_surface=palette.card_bg)
        self._progress.pack(fill="x", pady=(0, 8))
        self._progress.set_progress(1.0)

        self._countdown_var = tk.StringVar()
        tk.Label(
            card.body,
            textvariable=self._countdown_var,
            font=fonts.mono,
            fg=palette.warning_fg,
            bg=palette.card_bg,
            anchor="w",
        ).pack(fill="x", pady=(0, 14))

        btns = tk.Frame(card.body, bg=palette.card_bg)
        btns.pack(fill="x")

        FluentButton(
            btns,
            palette,
            fonts,
            animator,
            text="Giữ cài đặt",
            icon=ICONS["check"],
            variant="accent",
            command=self._keep,
            bg_surface=palette.card_bg,
        ).pack(side="left")

        FluentButton(
            btns,
            palette,
            fonts,
            animator,
            text="Khôi phục ngay",
            icon=ICONS["restore"],
            variant="standard",
            command=self._revert,
            bg_surface=palette.card_bg,
        ).pack(side="left", padx=(10, 0))

        self.protocol("WM_DELETE_WINDOW", self._revert)
        self.after(20, lambda: apply_window_dwm_theme(self, palette))
        self._tick()

    def _tick(self) -> None:
        if self._decided:
            return
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        elapsed = time.perf_counter() - self._start_time
        remaining = max(0.0, self._total_s - elapsed)
        self._progress.set_progress(remaining / self._total_s if self._total_s > 0 else 0.0)
        secs = int(remaining + 0.999)
        self._countdown_var.set(f"Tự động khôi phục sau {secs} giây...")
        if remaining <= 0.0:
            self._revert()
            return
        self._after_id = self.after(33, self._tick)

    def _cancel_timer(self) -> None:
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None

    def _keep(self) -> None:
        if self._decided:
            return
        self._decided = True
        self._cancel_timer()
        self.destroy()
        self._on_keep()

    def _revert(self) -> None:
        if self._decided:
            return
        self._decided = True
        self._cancel_timer()
        self.destroy()
        self._on_revert()


class TrueStretchedApp(tk.Tk):
    """Windows 11 Settings / PowerToys styled True Stretched NVIDIA desktop app."""

    def __init__(self) -> None:
        set_windows_app_id()
        super().__init__()
        self.title("True Stretched NVIDIA")
        apply_window_icon(self, apply_default=True)
        self.geometry("1140x760")
        self.minsize(900, 640)

        self.logger = AppLogger()
        self.orchestrator = TrueStretchedOrchestrator(self.logger)
        self.prefs: UserPreferences = load_preferences()

        # Respect system reduced motion on first boot, then user setting
        sys_anim = detect_windows_animations_enabled()
        initial_anim = bool(self.prefs.animations_enabled and sys_anim)

        self.palette: ThemePalette = resolve_palette(self.prefs.theme_mode)
        self.fonts: FontSet = resolve_fonts(self)
        self.animator = AnimationEngine(self, enabled=initial_anim, frame_ms=10)

        self.configure(bg=self.palette.bg_mica)

        self.monitors: List[MonitorInfo] = []
        self.presets: List[StretchPreset] = []
        self.is_stretched_active = False
        self._busy = False
        self._restoring_prefs = True
        self._current_page = "home"
        self._manual_nav_toggle = False
        self._last_win_w = 0
        self._resize_nav_after: Optional[str] = None
        self._log_poll_after_id: Optional[str] = None
        self._log_entries: List[Tuple[str, str, str, bool]] = []  # (ts, level, msg, is_raw)
        self._log_filter = "ALL"

        # Theme tracking registries
        self._page_scrolls: Dict[str, FluentScrollFrame] = {}
        self._page_frames: Dict[str, tk.Frame] = {}
        self._themed_fluent: List = []
        self._themed_bg_labels: List[Tuple[tk.Label, str, str]] = []  # (label, bg_attr, fg_attr)
        self._themed_bg_frames: List[Tuple[tk.Frame, str]] = []       # (frame, bg_attr)
        self._themed_entries: List[tk.Entry] = []
        self._themed_spinboxes: List[tk.Spinbox] = []
        self._themed_dividers: List[tk.Frame] = []
        self._step_badges: Dict[str, List[FluentStatusBadge]] = {k: [] for k, *_ in STEP_DEFINITIONS}
        self._theme_cards: Dict[str, FluentThemePreviewCard] = {}
        self._log_filter_btns: Dict[str, FluentButton] = {}
        self._valorant_profiles: List[ValorantProfileInfo] = []

        # Step toggle vars initialized from saved preferences
        st = self.prefs.steps
        self.var_step_nvidia_res = tk.BooleanVar(value=st.create_nvidia_profile)
        self.var_step_nvidia_scale = tk.BooleanVar(value=st.set_nvidia_fullscreen_scaling)
        self.var_step_mon_driver = tk.BooleanVar(value=st.disable_monitor_driver)
        self.var_step_valorant_ini = tk.BooleanVar(value=st.configure_valorant_ini)
        self.var_step_win_res = tk.BooleanVar(value=st.set_windows_resolution)
        self.var_step_mouse_accel = tk.BooleanVar(value=st.configure_mouse_precision)
        self.var_enhance_pointer_precision = tk.StringVar(
            value="Bật" if st.enhance_pointer_precision else "Tắt (Khuyên dùng cho FPS)"
        )
        self.var_confirm_timeout = tk.BooleanVar(value=st.require_confirm_timeout)
        self.var_confirm_seconds = tk.IntVar(value=st.confirm_timeout_seconds)
        self.var_test_mode = tk.BooleanVar(value=st.test_mode_before_apply)
        self.var_enforce_safe_hz = tk.BooleanVar(value=st.enforce_safe_max_hz)
        self.var_auto_max_hz = tk.BooleanVar(value=self.prefs.auto_max_safe_hz)
        self.var_scaling_performer = tk.StringVar(
            value="GPU (Full-screen Stretched)"
            if st.scaling_performer != "display"
            else "Display (Màn hình tự scale)"
        )
        self.var_auto_watch = tk.BooleanVar(value=st.auto_watch_valorant)
        self.var_custom_val_dir = tk.StringVar(value=st.custom_valorant_config_dir)
        self.var_animations = tk.BooleanVar(value=self.prefs.animations_enabled)

        # Selection vars
        self.var_monitor = tk.StringVar()
        self.var_preset = tk.StringVar()
        self.var_custom_w = tk.StringVar(value=str(self.prefs.target_width))
        self.var_custom_h = tk.StringVar(value=str(self.prefs.target_height))
        self.var_target_hz = tk.IntVar(value=self.prefs.target_hz or 60)
        self.var_max_hz_label = tk.StringVar(value="Max an toàn: -- Hz")
        self.var_hotkey_label = tk.StringVar(value="Ctrl+Shift+F12")
        self.var_val_profile_filter = tk.StringVar(value="Tất cả tài khoản")
        mode_labels = {
            1: "Windowed Fullscreen (1 - Khuyên dùng)",
            0: "Fullscreen (0)",
            2: "Legacy Mode (2)",
        }
        self.var_val_display_mode = tk.StringVar(
            value=mode_labels.get(st.valorant_fullscreen_mode, mode_labels[1])
        )

        self._configure_ttk_styles()
        self._build_shell()
        self.bind_all("<MouseWheel>", self._on_global_mousewheel, add="+")
        self.report_callback_exception = self._handle_tk_exception

        # Global Panic Hotkey
        self._hotkey = GlobalPanicHotkey(
            on_trigger=lambda: self.after(0, self._emergency_restore),
            on_status=lambda ok, label: self.after(0, self._on_hotkey_status, ok, label),
        )
        self._hotkey.start()

        # Optional Valorant Watcher
        self._watcher = ValorantWatcher(
            on_valorant_started=lambda: self.after(0, self._on_watcher_started),
            on_valorant_stopped=lambda: self.after(0, self._on_watcher_stopped),
        )
        if self.var_auto_watch.get():
            self._watcher.start()

        self.protocol("WM_DELETE_WINDOW", self._on_close)

        # Load historical logs, monitors, and profiles
        self._load_existing_logs()
        self._refresh_monitors(apply_saved_prefs=True)
        self._refresh_valorant_profiles()
        self._restoring_prefs = False
        self._navigate_to("home", animate=False)
        self._poll_logs()
        self.after(30, lambda: apply_window_dwm_theme(self, self.palette))
        self.after(300, self._check_pending_recovery)

    # --- Theme & TTK Style Helpers ---

    def _reg_frame(self, frame: tk.Frame, bg_attr: str = "bg_content") -> tk.Frame:
        self._themed_bg_frames.append((frame, bg_attr))
        return frame

    def _reg_label(self, label: tk.Label, bg_attr: str = "bg_content", fg_attr: str = "text_primary") -> tk.Label:
        self._themed_bg_labels.append((label, bg_attr, fg_attr))
        return label

    def _reg_fluent(self, widget, *extra):
        self._themed_fluent.append((widget, extra))
        return widget

    def _configure_ttk_styles(self) -> None:
        p = self.palette
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "Fluent.TCombobox",
            fieldbackground=p.control_input_bg,
            background=p.control_bg,
            foreground=p.text_primary,
            bordercolor=p.control_border,
            lightcolor=p.control_border,
            darkcolor=p.control_border,
            arrowcolor=p.text_secondary,
            padding=6,
            font=self.fonts.body,
        )
        style.map(
            "Fluent.TCombobox",
            fieldbackground=[("readonly", p.control_input_bg), ("disabled", p.control_bg)],
            background=[("active", p.control_hover), ("readonly", p.control_bg)],
            foreground=[("readonly", p.text_primary), ("disabled", p.text_disabled)],
            selectbackground=[("readonly", p.control_input_bg)],
            selectforeground=[("readonly", p.text_primary)],
            bordercolor=[("focus", p.accent), ("active", p.control_border)],
        )
        # Ensure dropdown Listbox respects Light & Dark theme
        self.option_add("*TCombobox*Listbox.background", p.card_bg)
        self.option_add("*TCombobox*Listbox.foreground", p.text_primary)
        self.option_add("*TCombobox*Listbox.selectBackground", p.accent)
        self.option_add("*TCombobox*Listbox.selectForeground", p.text_on_accent)
        self.option_add("*TCombobox*Listbox.font", f"{{{self.fonts.text_family}}} 9")

    def _on_quick_theme_toggle(self) -> None:
        next_mode = "light" if self.palette.mode == "dark" else "dark"
        self.set_theme_mode(next_mode)

    def set_theme_mode(self, mode: str, animate: bool = True) -> None:
        normalized = mode.lower() if mode.lower() in ("system", "light", "dark") else "system"
        self.prefs.theme_mode = normalized
        target_palette = resolve_palette(normalized)
        start_palette = self.palette

        for m, card in self._theme_cards.items():
            card.set_selected(m == normalized)

        self._persist_preferences()

        if not animate or not self.animator.enabled or start_palette.mode == target_palette.mode:
            self._apply_palette_now(target_palette)
            return

        # Smooth cross-fade for shell surfaces, then crisp final apply across all widgets
        def frame(u: float) -> None:
            mid = interpolate_palette(start_palette, target_palette, u)
            try:
                self.configure(bg=mid.bg_mica)
                self._content_shell.configure(bg=mid.bg_content, highlightbackground=mid.bg_content_border)
                self._page_host.configure(bg=mid.bg_content)
                self._nav.configure(bg=mid.bg_mica)
            except tk.TclError:
                pass

        self.animator.animate(
            "theme_fade",
            170,
            frame,
            easing=ease_out_fluent,
            on_complete=lambda: self._apply_palette_now(target_palette),
        )

    def _apply_palette_now(self, palette: ThemePalette) -> None:
        self.palette = palette
        self.configure(bg=palette.bg_mica)
        self._configure_ttk_styles()
        apply_window_dwm_theme(self, palette)

        self._content_shell.configure(bg=palette.bg_content, highlightbackground=palette.bg_content_border)
        self._page_host.configure(bg=palette.bg_content)
        self._nav.apply_theme(palette)

        for sf in self._page_scrolls.values():
            sf.apply_theme(palette)
        for pf in self._page_frames.values():
            try:
                pf.configure(bg=palette.bg_content)
            except tk.TclError:
                pass
        for fr, bg_attr in self._themed_bg_frames:
            try:
                fr.configure(bg=getattr(palette, bg_attr))
            except tk.TclError:
                pass
        for lbl, bg_attr, fg_attr in self._themed_bg_labels:
            try:
                lbl.configure(bg=getattr(palette, bg_attr), fg=getattr(palette, fg_attr))
            except tk.TclError:
                pass
        for div in self._themed_dividers:
            try:
                div.configure(bg=palette.divider)
            except tk.TclError:
                pass
        for entry in self._themed_entries:
            try:
                entry.configure(
                    bg=palette.control_input_bg,
                    fg=palette.text_primary,
                    insertbackground=palette.text_primary,
                    highlightbackground=palette.control_border,
                    highlightcolor=palette.accent,
                )
            except tk.TclError:
                pass
        for sp in self._themed_spinboxes:
            try:
                sp.configure(
                    bg=palette.control_input_bg,
                    fg=palette.text_primary,
                    buttonbackground=palette.control_bg,
                    insertbackground=palette.text_primary,
                    highlightbackground=palette.control_border,
                    highlightcolor=palette.accent,
                )
            except tk.TclError:
                pass

        for widget, extra in self._themed_fluent:
            try:
                if extra:
                    bg_val = getattr(palette, extra[0])
                    widget.apply_theme(palette, bg_val)
                else:
                    widget.apply_theme(palette)
            except tk.TclError:
                pass

        for card in self._theme_cards.values():
            card.apply_theme(palette)

        # Log widget & tags
        if hasattr(self, "_log_text"):
            self._log_box.configure(bg=palette.log_bg, highlightbackground=palette.card_border)
            self._log_text.configure(bg=palette.log_bg, fg=palette.text_primary, insertbackground=palette.text_primary)
            self._log_text.tag_configure("INFO", foreground=palette.log_info)
            self._log_text.tag_configure("SUCCESS", foreground=palette.log_success)
            self._log_text.tag_configure("WARNING", foreground=palette.log_warning)
            self._log_text.tag_configure("ERROR", foreground=palette.log_error)
            self._log_scrollbar.configure(
                bg=palette.scrollbar_thumb,
                troughcolor=palette.scrollbar_track,
                activebackground=palette.scrollbar_thumb_hover,
            )

        self._update_admin_visuals()
        self._redraw_preview(animate=False)

    # --- Shell & Navigation ---

    def _build_shell(self) -> None:
        p = self.palette

        nav_items = [
            NavItemSpec("home", "Tổng quan", ICONS["home"]),
            NavItemSpec("display", "Màn hình & Độ phân giải", ICONS["display"]),
            NavItemSpec("pipeline", "Quy trình & An toàn", ICONS["pipeline"]),
            NavItemSpec("valorant", "Tài khoản Valorant", ICONS["valorant"]),
            NavItemSpec("logs", "Nhật ký hoạt động", ICONS["logs"]),
            NavItemSpec("appearance", "Giao diện & Hệ thống", ICONS["appearance"], footer=True),
        ]

        self._nav = FluentNavPane(
            self,
            p,
            self.fonts,
            self.animator,
            items=nav_items,
            on_select=lambda k: self._navigate_to(k, animate=True),
            on_quick_theme_toggle=self._on_quick_theme_toggle,
            initial_key="home",
            on_manual_toggle=lambda _exp: setattr(self, "_manual_nav_toggle", True),
            on_layout_sync=self._sync_content_shell_left,
        )
        self._nav.place(x=0, y=0, width=FluentNavPane.EXPANDED_W, relheight=1.0)

        # Main WinUI 3 rounded content surface area
        self._content_shell = tk.Frame(
            self,
            bg=p.bg_content,
            highlightbackground=p.bg_content_border,
            highlightthickness=1,
        )
        self._content_shell.place(
            x=FluentNavPane.EXPANDED_W,
            y=4,
            relwidth=1.0,
            width=-(FluentNavPane.EXPANDED_W + 8),
            relheight=1.0,
            height=-12,
        )
        self._content_shell.bind("<Configure>", self._on_shell_resize, add="+")

        # Always-visible 2-line activity status footer pinned to the bottom
        self._status_footer = self._reg_fluent(
            FluentStatusFooter(
                self._content_shell,
                p,
                self.fonts,
                self.animator,
                on_open_logs=lambda: self._navigate_to("logs", animate=True),
            )
        )
        self._status_footer.pack(side="bottom", fill="x")

        self._page_host = tk.Frame(self._content_shell, bg=p.bg_content)
        self._page_host.pack(fill="both", expand=True)

        self._nav.lift()

        # Build all 6 pages upfront so every var/control is immediately available
        self._build_page_home()
        self._build_page_display()
        self._build_page_pipeline()
        self._build_page_valorant()
        self._build_page_logs()
        self._build_page_appearance()

        for sf in self._page_scrolls.values():
            sf.bind_new_children()

    def _sync_content_shell_left(self, nav_w: int) -> None:
        try:
            self._content_shell.place_configure(x=nav_w, width=-(nav_w + 8))
        except tk.TclError:
            pass

    def _on_global_mousewheel(self, event: tk.Event) -> Optional[str]:
        try:
            widget = event.widget
            if isinstance(widget, tk.Text):
                return None
            top = widget.winfo_toplevel()
            if getattr(top, "_is_dropdown_popup", False):
                return None
            if top is not self:
                return None
        except Exception:
            return None
        sf = self._page_scrolls.get(self._current_page)
        if sf is not None:
            return sf.handle_mousewheel(event)
        return None

    def _create_scrollable_page(self, key: str, title: str, subtitle: str = "") -> tk.Frame:
        sf = FluentScrollFrame(self._page_host, self.palette, self.animator, padx=28, pady=22)
        self._page_scrolls[key] = sf
        self._page_frames[key] = sf

        hdr = self._reg_frame(tk.Frame(sf.inner, bg=self.palette.bg_content), "bg_content")
        hdr.pack(fill="x", pady=(0, 14))
        left = self._reg_frame(tk.Frame(hdr, bg=self.palette.bg_content), "bg_content")
        left.pack(side="left", fill="x", expand=True)
        lbl = self._reg_label(
            tk.Label(left, text=title, font=self.fonts.page_title, fg=self.palette.text_primary, bg=self.palette.bg_content, anchor="w"),
            "bg_content",
            "text_primary",
        )
        lbl.pack(anchor="w")
        if subtitle:
            self._reg_label(
                tk.Label(left, text=subtitle, font=self.fonts.body, fg=self.palette.text_secondary, bg=self.palette.bg_content, anchor="w"),
                "bg_content",
                "text_secondary",
            ).pack(anchor="w", pady=(2, 0))
        hdr._right_slot = self._reg_frame(tk.Frame(hdr, bg=self.palette.bg_content), "bg_content")  # type: ignore[attr-defined]
        hdr._right_slot.pack(side="right", anchor="ne")  # type: ignore[attr-defined]
        sf._header_right = hdr._right_slot  # type: ignore[attr-defined]
        return sf.inner

    def _section_heading(self, parent: tk.Frame, text: str, pady: Tuple[int, int] = (14, 6)) -> tk.Label:
        lbl = self._reg_label(
            tk.Label(parent, text=text, font=self.fonts.section, fg=self.palette.text_primary, bg=self.palette.bg_content, anchor="w"),
            "bg_content",
            "text_primary",
        )
        lbl.pack(fill="x", pady=pady)
        return lbl

    def _navigate_to(self, key: str, animate: bool = True) -> None:
        if key not in self._page_frames:
            return
        self._current_page = key
        self._nav.select(key, notify=False)

        for k, frame in self._page_frames.items():
            if k != key:
                frame.place_forget()

        target = self._page_frames[key]
        sf = self._page_scrolls.get(key)
        if sf is not None:
            sf.scroll_to_top()

        if not animate or not self.animator.enabled:
            self.animator.cancel("page_enter")
            target.place(x=0, y=0, relwidth=1.0, relheight=1.0)
            return

        def frame(u: float) -> None:
            offset_y = int(round((1.0 - u) * 22.0))
            target.place(x=0, y=offset_y, relwidth=1.0, relheight=1.0)

        self.animator.animate("page_enter", 210, frame, easing=ease_out_fluent)

    def _on_shell_resize(self, _event: tk.Event) -> None:
        try:
            win_w = self.winfo_width()
        except tk.TclError:
            return
        if win_w <= 1 or win_w == self._last_win_w:
            return
        self._last_win_w = win_w
        if self._manual_nav_toggle:
            return
        if self._resize_nav_after is not None:
            try:
                self.after_cancel(self._resize_nav_after)
            except tk.TclError:
                pass
        self._resize_nav_after = self.after(120, lambda: self._apply_responsive_nav(win_w))

    def _apply_responsive_nav(self, width: int) -> None:
        self._resize_nav_after = None
        if self._manual_nav_toggle:
            return
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        if width < 960 and self._nav.is_expanded:
            self._nav.set_expanded(False, animate=True)
        elif width >= 1040 and not self._nav.is_expanded:
            self._nav.set_expanded(True, animate=True)

    # --- Page 1: Tổng quan (Home) ---

    def _build_page_home(self) -> None:
        p = self.palette
        body = self._create_scrollable_page(
            "home", "Tổng quan", "Quản lý nhanh chế độ True Stretched và trạng thái màn hình cho Valorant."
        )
        hr = self._page_scrolls["home"]._header_right  # type: ignore[attr-defined]

        self._hotkey_pill = self._reg_fluent(
            FluentStatusBadge(hr, p, self.fonts, status="info", detail="Ctrl+Shift+F12", bg_surface=p.bg_content),
            "bg_content",
        )
        self._hotkey_pill.pack(side="left", padx=(0, 8), pady=(6, 0))

        self._admin_badge = self._reg_fluent(
            FluentStatusBadge(hr, p, self.fonts, status="done", detail="Administrator", bg_surface=p.bg_content),
            "bg_content",
        )
        self._admin_btn = self._reg_fluent(
            FluentButton(
                hr,
                p,
                self.fonts,
                self.animator,
                text="Cấp quyền Admin",
                icon=ICONS["shield"],
                variant="standard",
                command=self._request_admin,
                bg_surface=p.bg_content,
            ),
            "bg_content",
        )
        self._update_admin_visuals()

        # Hero Status Card
        hero = self._reg_fluent(FluentCard(body, p, radius=8, padx=20, pady=16, bg_outer=p.bg_content), "bg_content")
        hero.pack(fill="x", pady=(0, 10))
        hbody = hero.body

        top = self._reg_frame(tk.Frame(hbody, bg=p.card_bg), "card_bg")
        top.pack(fill="x")

        left = self._reg_frame(tk.Frame(top, bg=p.card_bg), "card_bg")
        left.pack(side="left", fill="x", expand=True)

        status_row = self._reg_frame(tk.Frame(left, bg=p.card_bg), "card_bg")
        status_row.pack(anchor="w")

        self._status_dot = self._reg_label(
            tk.Label(status_row, text="●", font=("Segoe UI", 12), fg=p.text_tertiary, bg=p.card_bg),
            "card_bg",
            "text_tertiary",
        )
        self._status_dot.pack(side="left", padx=(0, 8))

        self._status_text = self._reg_label(
            tk.Label(status_row, text="Màn hình gốc (Native)", font=self.fonts.subtitle, fg=p.text_primary, bg=p.card_bg),
            "card_bg",
            "text_primary",
        )
        self._status_text.pack(side="left")

        self._hero_summary = self._reg_label(
            tk.Label(
                left,
                text="Chưa chọn màn hình",
                font=self.fonts.body,
                fg=p.text_secondary,
                bg=p.card_bg,
                anchor="w",
            ),
            "card_bg",
            "text_secondary",
        )
        self._hero_summary.pack(anchor="w", pady=(4, 0))

        actions = self._reg_frame(tk.Frame(top, bg=p.card_bg), "card_bg")
        actions.pack(side="right", padx=(16, 0))

        self._toggle_btn = self._reg_fluent(
            FluentButton(
                actions,
                p,
                self.fonts,
                self.animator,
                text="Bật True Stretched",
                icon=ICONS["play"],
                variant="accent",
                height=36,
                padx=18,
                command=self._on_toggle_clicked,
                bg_surface=p.card_bg,
            ),
            "card_bg",
        )
        self._toggle_btn.pack(side="left")

        self._emergency_btn = self._reg_fluent(
            FluentButton(
                actions,
                p,
                self.fonts,
                self.animator,
                text="Khôi phục khẩn cấp",
                icon=ICONS["restore"],
                variant="standard",
                height=36,
                padx=14,
                command=self._emergency_restore,
                bg_surface=p.card_bg,
            ),
            "card_bg",
        )
        self._emergency_btn.pack(side="left", padx=(8, 0))

        self._hero_progress = self._reg_fluent(
            FluentProgressBar(hbody, p, self.animator, height=4, bg_surface=p.card_bg),
            "card_bg",
        )
        self._hero_progress.pack(fill="x", pady=(14, 0))

        # Contextual warning InfoBar (shown only when needed)
        self._home_infobar = self._reg_fluent(
            FluentInfoBar(body, p, self.fonts, severity="warning", title="", message="", bg_outer=p.bg_content),
            "bg_content",
        )
        self._home_infobar_visible = False

        # Viewport Preview Card
        prev_card = self._reg_fluent(FluentCard(body, p, radius=6, padx=16, pady=14, bg_outer=p.bg_content), "bg_content")
        prev_card.pack(fill="x", pady=(0, 10))
        self._reg_label(
            tk.Label(prev_card.body, text="Mô phỏng tỉ lệ hiển thị", font=self.fonts.body_strong, fg=p.text_primary, bg=p.card_bg, anchor="w"),
            "card_bg",
            "text_primary",
        ).pack(fill="x", pady=(0, 8))

        self._preview_home = ViewportPreviewCanvas(prev_card.body, p, self.fonts, self.animator, height=192)
        self._preview_home.pack(fill="x")
        self._reg_fluent(self._preview_home)

        self._preview_meta = self._reg_label(
            tk.Label(prev_card.body, text="", font=self.fonts.mono, fg=p.text_secondary, bg=p.card_bg, anchor="w"),
            "card_bg",
            "text_secondary",
        )
        self._preview_meta.pack(fill="x", pady=(8, 0))

        # Quick settings cards
        self._section_heading(body, "Cài đặt nhanh")

        auto_watch_card = self._reg_fluent(
            FluentSettingsCard(
                body,
                p,
                self.fonts,
                title="Tự động bật/tắt theo Valorant (Auto-Watch)",
                description="Tự động kích hoạt True Stretched khi mở game và khôi phục màn hình gốc khi thoát.",
                icon=ICONS["bolt"],
                bg_outer=p.bg_content,
            ),
            "bg_content",
        )
        auto_watch_card.pack(fill="x", pady=(0, 6))
        self._reg_fluent(
            FluentToggleSwitch(
                auto_watch_card.control_frame,
                p,
                self.fonts,
                self.animator,
                variable=self.var_auto_watch,
                command=self._on_auto_watch_toggled,
                bg_surface=p.card_bg,
            ),
            "card_bg",
        ).pack(side="right")

        self._quick_display_card = self._reg_fluent(
            FluentSettingsCard(
                body,
                p,
                self.fonts,
                title="Màn hình & Độ phân giải đang chọn",
                description="Nhấn để tùy chỉnh màn hình, preset, Hz an toàn và profile NVIDIA.",
                icon=ICONS["display"],
                on_click=lambda: self._navigate_to("display", animate=True),
                animator=self.animator,
                bg_outer=p.bg_content,
            ),
            "bg_content",
        )
        self._quick_display_card.pack(fill="x", pady=(0, 6))

        # Live Pipeline Overview Expander
        self._home_pipeline_exp = self._reg_fluent(
            FluentExpander(
                body,
                p,
                self.fonts,
                self.animator,
                title="Tiến trình kích hoạt (Bước 0–6)",
                description="Xem trực tiếp trạng thái thực thi của từng bước khi bật hoặc khôi phục.",
                icon=ICONS["pipeline"],
                expanded=False,
                bg_outer=p.bg_content,
            ),
            "bg_content",
        )
        self._home_pipeline_exp.pack(fill="x", pady=(0, 6))

        for key, label_txt, _desc, _icon in STEP_DEFINITIONS:
            row = self._reg_frame(tk.Frame(self._home_pipeline_exp.content, bg=p.card_bg_secondary), "card_bg_secondary")
            row.pack(fill="x", pady=3)
            self._reg_label(
                tk.Label(row, text=label_txt, font=self.fonts.body, fg=p.text_primary, bg=p.card_bg_secondary, anchor="w"),
                "card_bg_secondary",
                "text_primary",
            ).pack(side="left")
            badge = self._reg_fluent(
                FluentStatusBadge(row, p, self.fonts, status="pending", detail="Chờ", bg_surface=p.card_bg_secondary),
                "card_bg_secondary",
            )
            badge.pack(side="right")
            self._step_badges[key].append(badge)

    # --- Page 2: Màn hình & Độ phân giải ---

    def _build_page_display(self) -> None:
        p = self.palette
        body = self._create_scrollable_page(
            "display",
            "Màn hình & Độ phân giải",
            "Chọn màn hình mục tiêu, preset True Stretched và quản lý tần số quét an toàn (không OC).",
        )

        # Live preview card synchronized with Home
        prev_card = self._reg_fluent(FluentCard(body, p, radius=6, padx=16, pady=12, bg_outer=p.bg_content), "bg_content")
        prev_card.pack(fill="x", pady=(0, 10))
        self._preview_display = ViewportPreviewCanvas(prev_card.body, p, self.fonts, self.animator, height=168)
        self._preview_display.pack(fill="x")
        self._reg_fluent(self._preview_display)

        # Monitor Selection Card
        mon_card = self._reg_fluent(
            FluentSettingsCard(
                body,
                p,
                self.fonts,
                title="Màn hình mục tiêu",
                description="Chọn đúng màn hình chạy Valorant (chỉ màn hình này bị tắt driver khi kích hoạt).",
                icon=ICONS["display"],
                bg_outer=p.bg_content,
            ),
            "bg_content",
        )
        mon_card.pack(fill="x", pady=(0, 6))
        self._mon_combo = self._reg_fluent(
            FluentDropdown(
                mon_card.control_frame,
                p,
                self.fonts,
                self.animator,
                textvariable=self.var_monitor,
                width=290,
                on_select=lambda: self._on_monitor_changed(preserve_custom=False),
                bg_surface=p.card_bg,
            ),
            "card_bg",
        )
        self._mon_combo.pack(side="left", padx=(0, 8))
        self._reg_fluent(
            FluentButton(
                mon_card.control_frame,
                p,
                self.fonts,
                self.animator,
                text="Làm mới",
                icon=ICONS["refresh"],
                command=lambda: self._refresh_monitors(apply_saved_prefs=False),
                bg_surface=p.card_bg,
            ),
            "card_bg",
        ).pack(side="left")

        # Preset Card
        preset_card = self._reg_fluent(
            FluentSettingsCard(
                body,
                p,
                self.fonts,
                title="Preset True Stretched",
                description="Chọn nhanh tỉ lệ chuẩn hoặc đồng bộ custom resolution từ NVIDIA Control Panel.",
                icon=ICONS["settings"],
                bg_outer=p.bg_content,
            ),
            "bg_content",
        )
        preset_card.pack(fill="x", pady=(0, 6))
        self._preset_combo = self._reg_fluent(
            FluentDropdown(
                preset_card.control_frame,
                p,
                self.fonts,
                self.animator,
                textvariable=self.var_preset,
                width=240,
                on_select=self._on_preset_changed,
                bg_surface=p.card_bg,
            ),
            "card_bg",
        )
        self._preset_combo.pack(side="left", padx=(0, 6))

        self._reg_fluent(
            FluentButton(
                preset_card.control_frame,
                p,
                self.fonts,
                self.animator,
                text="Lưu preset",
                icon=ICONS["add"],
                command=self._save_custom_preset,
                bg_surface=p.card_bg,
            ),
            "card_bg",
        ).pack(side="left", padx=(0, 4))
        self._reg_fluent(
            FluentButton(
                preset_card.control_frame,
                p,
                self.fonts,
                self.animator,
                text="",
                icon=ICONS["delete"],
                variant="subtle",
                command=self._delete_custom_preset,
                bg_surface=p.card_bg,
                min_width=34,
                padx=6,
            ),
            "card_bg",
        ).pack(side="left")

        # Custom Dimensions & Hz Expander (expanded by default)
        dim_exp = self._reg_fluent(
            FluentExpander(
                body,
                p,
                self.fonts,
                self.animator,
                title="Thông số tùy chỉnh & Tần số quét",
                description="Chỉnh thủ công chiều rộng, chiều cao và Hz mục tiêu (chặn overclock theo EDID).",
                icon=ICONS["bolt"],
                expanded=True,
                bg_outer=p.bg_content,
            ),
            "bg_content",
        )
        dim_exp.pack(fill="x", pady=(0, 10))
        dbody = dim_exp.content

        grid = self._reg_frame(tk.Frame(dbody, bg=p.card_bg_secondary), "card_bg_secondary")
        grid.pack(fill="x", pady=(0, 10))

        self._reg_label(tk.Label(grid, text="Chiều rộng (px)", font=self.fonts.caption, fg=p.text_secondary, bg=p.card_bg_secondary), "card_bg_secondary", "text_secondary").grid(row=0, column=0, sticky="w")
        self._reg_label(tk.Label(grid, text="Chiều cao (px)", font=self.fonts.caption, fg=p.text_secondary, bg=p.card_bg_secondary), "card_bg_secondary", "text_secondary").grid(row=0, column=1, sticky="w", padx=(14, 0))
        self._reg_label(tk.Label(grid, text="Tần số quét (Hz)", font=self.fonts.caption, fg=p.text_secondary, bg=p.card_bg_secondary), "card_bg_secondary", "text_secondary").grid(row=0, column=2, sticky="w", padx=(14, 0))

        e_w = tk.Entry(
            grid,
            textvariable=self.var_custom_w,
            width=11,
            font=self.fonts.mono,
            bg=p.control_input_bg,
            fg=p.text_primary,
            insertbackground=p.text_primary,
            relief="flat",
            highlightthickness=1,
            highlightbackground=p.control_border,
            highlightcolor=p.accent,
        )
        e_w.grid(row=1, column=0, sticky="w", pady=(4, 0), ipady=5)
        e_w.bind("<KeyRelease>", lambda _e: self._on_custom_dim_changed())
        self._themed_entries.append(e_w)

        e_h = tk.Entry(
            grid,
            textvariable=self.var_custom_h,
            width=11,
            font=self.fonts.mono,
            bg=p.control_input_bg,
            fg=p.text_primary,
            insertbackground=p.text_primary,
            relief="flat",
            highlightthickness=1,
            highlightbackground=p.control_border,
            highlightcolor=p.accent,
        )
        e_h.grid(row=1, column=1, sticky="w", padx=(14, 0), pady=(4, 0), ipady=5)
        e_h.bind("<KeyRelease>", lambda _e: self._on_custom_dim_changed())
        self._themed_entries.append(e_h)

        self._hz_spin = tk.Spinbox(
            grid,
            from_=60,
            to=540,
            textvariable=self.var_target_hz,
            width=8,
            font=self.fonts.mono,
            bg=p.control_input_bg,
            fg=p.text_primary,
            buttonbackground=p.control_bg,
            insertbackground=p.text_primary,
            relief="flat",
            highlightthickness=1,
            highlightbackground=p.control_border,
            highlightcolor=p.accent,
            command=self._redraw_preview,
        )
        self._hz_spin.grid(row=1, column=2, sticky="w", padx=(14, 0), pady=(4, 0), ipady=4)
        self._hz_spin.bind("<KeyRelease>", lambda _e: self._redraw_preview())
        self._themed_spinboxes.append(self._hz_spin)

        self._reg_label(
            tk.Label(grid, textvariable=self.var_max_hz_label, font=self.fonts.mono, fg=p.success_fg, bg=p.card_bg_secondary),
            "card_bg_secondary",
            "success_fg",
        ).grid(row=1, column=3, sticky="w", padx=(16, 0), pady=(4, 0))

        self._reg_fluent(
            FluentButton(
                grid,
                p,
                self.fonts,
                self.animator,
                text="Quét Max Hz",
                icon=ICONS["refresh"],
                command=self._scan_and_apply_max_hz,
                bg_surface=p.card_bg_secondary,
            ),
            "card_bg_secondary",
        ).grid(row=1, column=4, sticky="w", padx=(14, 0), pady=(4, 0))

        hz_opt_row = self._reg_frame(tk.Frame(dbody, bg=p.card_bg_secondary), "card_bg_secondary")
        hz_opt_row.pack(fill="x", pady=(4, 0))
        self._reg_label(
            tk.Label(
                hz_opt_row,
                text="Tự động quét & chọn Max Hz an toàn (không OC) cho FPS",
                font=self.fonts.body,
                fg=p.text_primary,
                bg=p.card_bg_secondary,
            ),
            "card_bg_secondary",
            "text_primary",
        ).pack(side="left")
        self._reg_fluent(
            FluentToggleSwitch(
                hz_opt_row,
                p,
                self.fonts,
                self.animator,
                variable=self.var_auto_max_hz,
                command=self._on_auto_max_hz_toggled,
                bg_surface=p.card_bg_secondary,
            ),
            "card_bg_secondary",
        ).pack(side="right")

        # NVIDIA Tools Section
        self._section_heading(body, "Công cụ NVIDIA & Hệ thống")

        nv_create_card = self._reg_fluent(
            FluentSettingsCard(
                body,
                p,
                self.fonts,
                title="Tạo profile Custom Resolution trên NVIDIA",
                description="Ghi trực tiếp độ phân giải mục tiêu vào driver NVIDIA bằng NVAPI (CVT-RB).",
                icon=ICONS["add"],
                bg_outer=p.bg_content,
            ),
            "bg_content",
        )
        nv_create_card.pack(fill="x", pady=(0, 6))
        self._create_nv_btn = self._reg_fluent(
            FluentButton(
                nv_create_card.control_frame,
                p,
                self.fonts,
                self.animator,
                text="Tạo profile NVIDIA",
                variant="accent",
                command=self._create_nvidia_profile_now,
                bg_surface=p.card_bg,
            ),
            "card_bg",
        )
        self._create_nv_btn.pack(side="right")

        nv_sync_card = self._reg_fluent(
            FluentSettingsCard(
                body,
                p,
                self.fonts,
                title="Đồng bộ preset từ NVIDIA Control Panel",
                description="Đọc các Custom Resolution bạn đã tạo thủ công trong NVIDIA Control Panel.",
                icon=ICONS["refresh"],
                bg_outer=p.bg_content,
            ),
            "bg_content",
        )
        nv_sync_card.pack(fill="x", pady=(0, 6))
        self._reg_fluent(
            FluentButton(
                nv_sync_card.control_frame,
                p,
                self.fonts,
                self.animator,
                text="Cập nhật từ NVIDIA",
                command=self._sync_nvidia_profiles,
                bg_surface=p.card_bg,
            ),
            "card_bg",
        ).pack(side="right")

        diag_card = self._reg_fluent(
            FluentSettingsCard(
                body,
                p,
                self.fonts,
                title="Kiểm tra hệ thống (Pre-flight Dry Run)",
                description="Kiểm tra quyền Admin, NVAPI, trạng thái PnP driver và cấu hình Valorant mà không thay đổi máy.",
                icon=ICONS["diagnostic"],
                bg_outer=p.bg_content,
            ),
            "bg_content",
        )
        diag_card.pack(fill="x", pady=(0, 6))
        self._reg_fluent(
            FluentButton(
                diag_card.control_frame,
                p,
                self.fonts,
                self.animator,
                text="Kiểm tra hệ thống",
                command=self._run_diagnostics,
                bg_surface=p.card_bg,
            ),
            "card_bg",
        ).pack(side="right")

        nvcp_card = self._reg_fluent(
            FluentSettingsCard(
                body,
                p,
                self.fonts,
                title="Mở NVIDIA Control Panel",
                description="Tạo độ phân giải thủ công hoặc kiểm tra Adjust desktop size and position.",
                icon=ICONS["external"],
                on_click=NvidiaController.open_nvidia_control_panel,
                animator=self.animator,
                bg_outer=p.bg_content,
            ),
            "bg_content",
        )
        nvcp_card.pack(fill="x", pady=(0, 6))

    # --- Page 3: Quy trình & An toàn ---

    def _build_page_pipeline(self) -> None:
        p = self.palette
        body = self._create_scrollable_page(
            "pipeline",
            "Quy trình & An toàn",
            "Bật/tắt từng bước thực thi, chỉnh Scaling, chuột và cơ chế xác nhận tự động khôi phục.",
        )
        hr = self._page_scrolls["pipeline"]._header_right  # type: ignore[attr-defined]
        self._reg_fluent(
            FluentButton(
                hr,
                p,
                self.fonts,
                self.animator,
                text="Đặt lại mặc định",
                icon=ICONS["reset"],
                command=self._reset_preferences,
                bg_surface=p.bg_content,
            ),
            "bg_content",
        ).pack(side="right", pady=(6, 0))

        self._section_heading(body, "Các bước kích hoạt (0–6)", pady=(0, 6))

        step_vars: Dict[str, Optional[tk.BooleanVar]] = {
            "backup": None,
            "nvidia_res": self.var_step_nvidia_res,
            "nvidia_scale": self.var_step_nvidia_scale,
            "valorant_ini": self.var_step_valorant_ini,
            "win_res": self.var_step_win_res,
            "mon_driver": self.var_step_mon_driver,
            "mouse_accel": self.var_step_mouse_accel,
        }

        for key, title, desc, icon_name in STEP_DEFINITIONS:
            sc = self._reg_fluent(
                FluentSettingsCard(
                    body,
                    p,
                    self.fonts,
                    title=title,
                    description=desc,
                    icon=ICONS[icon_name],
                    bg_outer=p.bg_content,
                    pady=11,
                ),
                "bg_content",
            )
            sc.pack(fill="x", pady=(0, 5))

            badge = self._reg_fluent(
                FluentStatusBadge(sc.control_frame, p, self.fonts, status="pending", detail="Chờ", bg_surface=p.card_bg),
                "card_bg",
            )
            badge.pack(side="left", padx=(0, 12))
            self._step_badges[key].append(badge)

            var = step_vars.get(key)
            if var is not None:
                self._reg_fluent(
                    FluentToggleSwitch(
                        sc.control_frame,
                        p,
                        self.fonts,
                        self.animator,
                        variable=var,
                        command=self._persist_preferences,
                        show_label=False,
                        bg_surface=p.card_bg,
                    ),
                    "card_bg",
                ).pack(side="right")
            else:
                self._reg_label(
                    tk.Label(sc.control_frame, text="Bắt buộc", font=self.fonts.caption, fg=p.text_tertiary, bg=p.card_bg),
                    "card_bg",
                    "text_tertiary",
                ).pack(side="right", padx=(6, 4))

        self._section_heading(body, "Tùy chỉnh NVIDIA Scaling & Chuột")

        scale_card = self._reg_fluent(
            FluentSettingsCard(
                body,
                p,
                self.fonts,
                title="Perform scaling on",
                description="Chọn GPU để kéo giãn đầy màn hình (Full-screen Stretched) không viền đen.",
                icon=ICONS["display"],
                bg_outer=p.bg_content,
            ),
            "bg_content",
        )
        scale_card.pack(fill="x", pady=(0, 6))
        self._scaling_combo = self._reg_fluent(
            FluentDropdown(
                scale_card.control_frame,
                p,
                self.fonts,
                self.animator,
                textvariable=self.var_scaling_performer,
                values=["GPU (Full-screen Stretched)", "Display (Màn hình tự scale)"],
                width=245,
                on_select=self._persist_preferences,
                bg_surface=p.card_bg,
            ),
            "card_bg",
        )
        self._scaling_combo.pack(side="left", padx=(0, 8))
        self._reg_fluent(
            FluentButton(
                scale_card.control_frame,
                p,
                self.fonts,
                self.animator,
                text="Áp dụng ngay",
                command=self._apply_scaling_now,
                bg_surface=p.card_bg,
            ),
            "card_bg",
        ).pack(side="left")

        mouse_card = self._reg_fluent(
            FluentSettingsCard(
                body,
                p,
                self.fonts,
                title="Enhance pointer precision",
                description="Tắt gia tốc chuột Windows để giữ cảm giác aim 1:1 chuẩn FPS.",
                icon=ICONS["mouse"],
                bg_outer=p.bg_content,
            ),
            "bg_content",
        )
        mouse_card.pack(fill="x", pady=(0, 6))
        self._mouse_combo = self._reg_fluent(
            FluentDropdown(
                mouse_card.control_frame,
                p,
                self.fonts,
                self.animator,
                textvariable=self.var_enhance_pointer_precision,
                values=["Tắt (Khuyên dùng cho FPS)", "Bật"],
                width=225,
                on_select=self._persist_preferences,
                bg_surface=p.card_bg,
            ),
            "card_bg",
        )
        self._mouse_combo.pack(side="left", padx=(0, 8))
        self._reg_fluent(
            FluentButton(
                mouse_card.control_frame,
                p,
                self.fonts,
                self.animator,
                text="Áp dụng ngay",
                command=self._apply_mouse_precision_now,
                bg_surface=p.card_bg,
            ),
            "card_bg",
        ).pack(side="left")

        self._section_heading(body, "An toàn & Khôi phục")

        safe_hz_card = self._reg_fluent(
            FluentSettingsCard(
                body,
                p,
                self.fonts,
                title="Chặn vượt ngưỡng Max Safe Hz (không overclock)",
                description="Giới hạn tần số quét tối đa theo dữ liệu EDID/DisplayID của màn hình.",
                icon=ICONS["shield"],
                bg_outer=p.bg_content,
            ),
            "bg_content",
        )
        safe_hz_card.pack(fill="x", pady=(0, 6))
        self._reg_fluent(
            FluentToggleSwitch(
                safe_hz_card.control_frame,
                p,
                self.fonts,
                self.animator,
                variable=self.var_enforce_safe_hz,
                command=self._on_safe_hz_toggled,
                bg_surface=p.card_bg,
            ),
            "card_bg",
        ).pack(side="right")

        cds_card = self._reg_fluent(
            FluentSettingsCard(
                body,
                p,
                self.fonts,
                title="Kiểm tra CDS_TEST trước khi áp dụng độ phân giải",
                description="Thử nghiệm tính hợp lệ của chế độ hiển thị bằng Win32 API trước khi chuyển đổi thật.",
                icon=ICONS["check"],
                bg_outer=p.bg_content,
            ),
            "bg_content",
        )
        cds_card.pack(fill="x", pady=(0, 6))
        self._reg_fluent(
            FluentToggleSwitch(
                cds_card.control_frame,
                p,
                self.fonts,
                self.animator,
                variable=self.var_test_mode,
                command=self._persist_preferences,
                bg_surface=p.card_bg,
            ),
            "card_bg",
        ).pack(side="right")

        timeout_card = self._reg_fluent(
            FluentSettingsCard(
                body,
                p,
                self.fonts,
                title="Xác nhận an toàn (Auto-Rollback)",
                description="Hiển thị hộp thoại đếm ngược (5–60 giây) và tự động khôi phục nếu màn hình không hiển thị.",
                icon=ICONS["restore"],
                bg_outer=p.bg_content,
            ),
            "bg_content",
        )
        timeout_card.pack(fill="x", pady=(0, 6))
        sec_spin = tk.Spinbox(
            timeout_card.control_frame,
            from_=5,
            to=60,
            textvariable=self.var_confirm_seconds,
            width=4,
            font=self.fonts.mono,
            bg=p.control_input_bg,
            fg=p.text_primary,
            buttonbackground=p.control_bg,
            insertbackground=p.text_primary,
            relief="flat",
            highlightthickness=1,
            highlightbackground=p.control_border,
            highlightcolor=p.accent,
            command=self._persist_preferences,
        )
        sec_spin.pack(side="left", padx=(0, 4), ipady=2)
        self._themed_spinboxes.append(sec_spin)
        self._reg_label(
            tk.Label(timeout_card.control_frame, text="giây", font=self.fonts.caption, fg=p.text_secondary, bg=p.card_bg),
            "card_bg",
            "text_secondary",
        ).pack(side="left", padx=(0, 12))
        self._reg_fluent(
            FluentToggleSwitch(
                timeout_card.control_frame,
                p,
                self.fonts,
                self.animator,
                variable=self.var_confirm_timeout,
                command=self._persist_preferences,
                bg_surface=p.card_bg,
            ),
            "card_bg",
        ).pack(side="right")

    # --- Page 4: Tài khoản Valorant ---

    def _build_page_valorant(self) -> None:
        p = self.palette
        body = self._create_scrollable_page(
            "valorant",
            "Tài khoản Valorant",
            "Quản lý thư mục cấu hình GameUserSettings.ini, đặt tên gợi nhớ cho từng tài khoản và Display Mode.",
        )

        self._val_infobar = self._reg_fluent(
            FluentInfoBar(body, p, self.fonts, severity="info", title="Quét profile", message="Đang quét...", bg_outer=p.bg_content),
            "bg_content",
        )
        self._val_infobar.pack(fill="x", pady=(0, 10))

        dir_card = self._reg_fluent(
            FluentSettingsCard(
                body,
                p,
                self.fonts,
                title="Thư mục cấu hình Valorant",
                description="Mặc định tự động quét trong %LOCALAPPDATA%\\VALORANT\\Saved\\Config.",
                icon=ICONS["folder"],
                bg_outer=p.bg_content,
            ),
            "bg_content",
        )
        dir_card.pack(fill="x", pady=(0, 6))
        self._reg_fluent(
            FluentButton(
                dir_card.control_frame,
                p,
                self.fonts,
                self.animator,
                text="Chọn thư mục...",
                icon=ICONS["folder"],
                command=self._browse_valorant_dir,
                bg_surface=p.card_bg,
            ),
            "card_bg",
        ).pack(side="left", padx=(0, 6))
        self._reg_fluent(
            FluentButton(
                dir_card.control_frame,
                p,
                self.fonts,
                self.animator,
                text="Quét lại",
                icon=ICONS["refresh"],
                command=self._refresh_valorant_profiles,
                bg_surface=p.card_bg,
            ),
            "card_bg",
        ).pack(side="left")

        prof_card = self._reg_fluent(
            FluentSettingsCard(
                body,
                p,
                self.fonts,
                title="Profile áp dụng",
                description="Áp dụng cho tất cả tài khoản hoặc chỉ một tài khoản cụ thể.",
                icon=ICONS["valorant"],
                bg_outer=p.bg_content,
            ),
            "bg_content",
        )
        prof_card.pack(fill="x", pady=(0, 6))
        self._val_profile_combo = self._reg_fluent(
            FluentDropdown(
                prof_card.control_frame,
                p,
                self.fonts,
                self.animator,
                textvariable=self.var_val_profile_filter,
                width=260,
                on_select=self._persist_preferences,
                bg_surface=p.card_bg,
            ),
            "card_bg",
        )
        self._val_profile_combo.pack(side="left", padx=(0, 8))
        self._reg_fluent(
            FluentButton(
                prof_card.control_frame,
                p,
                self.fonts,
                self.animator,
                text="Đặt tên nick...",
                icon=ICONS["edit"],
                command=self._rename_valorant_profile,
                bg_surface=p.card_bg,
            ),
            "card_bg",
        ).pack(side="left")

        mode_card = self._reg_fluent(
            FluentSettingsCard(
                body,
                p,
                self.fonts,
                title="Display Mode trong game",
                description="Windowed Fullscreen (1) + Fill là chế độ ổn định nhất cho True Stretched.",
                icon=ICONS["settings"],
                bg_outer=p.bg_content,
            ),
            "bg_content",
        )
        mode_card.pack(fill="x", pady=(0, 6))
        self._val_mode_combo = self._reg_fluent(
            FluentDropdown(
                mode_card.control_frame,
                p,
                self.fonts,
                self.animator,
                textvariable=self.var_val_display_mode,
                values=[
                    "Windowed Fullscreen (1 - Khuyên dùng)",
                    "Fullscreen (0)",
                    "Legacy Mode (2)",
                ],
                width=285,
                on_select=self._persist_preferences,
                bg_surface=p.card_bg,
            ),
            "card_bg",
        )
        self._val_mode_combo.pack(side="right")

    # --- Page 5: Nhật ký hoạt động (Logs) ---

    def _build_page_logs(self) -> None:
        p = self.palette
        page = self._reg_frame(tk.Frame(self._page_host, bg=p.bg_content, padx=28, pady=22), "bg_content")
        self._page_frames["logs"] = page

        hdr = self._reg_frame(tk.Frame(page, bg=p.bg_content), "bg_content")
        hdr.pack(fill="x", pady=(0, 12))
        left = self._reg_frame(tk.Frame(hdr, bg=p.bg_content), "bg_content")
        left.pack(side="left")
        self._reg_label(
            tk.Label(left, text="Nhật ký hoạt động", font=self.fonts.page_title, fg=p.text_primary, bg=p.bg_content),
            "bg_content",
            "text_primary",
        ).pack(anchor="w")
        self._reg_label(
            tk.Label(left, text="Theo dõi trực tiếp các lệnh Win32, NVAPI, PnP và lịch sử các phiên trước.", font=self.fonts.body, fg=p.text_secondary, bg=p.bg_content),
            "bg_content",
            "text_secondary",
        ).pack(anchor="w", pady=(2, 0))

        right = self._reg_frame(tk.Frame(hdr, bg=p.bg_content), "bg_content")
        right.pack(side="right", anchor="ne", pady=(6, 0))
        self._reg_fluent(
            FluentButton(
                right,
                p,
                self.fonts,
                self.animator,
                text="Mở thư mục Log",
                icon=ICONS["folder"],
                command=lambda: os.startfile(str(get_logs_dir())),
                bg_surface=p.bg_content,
            ),
            "bg_content",
        ).pack(side="left", padx=(0, 6))
        self._reg_fluent(
            FluentButton(
                right,
                p,
                self.fonts,
                self.animator,
                text="Xóa log",
                icon=ICONS["delete"],
                variant="subtle",
                command=self._clear_log,
                bg_surface=p.bg_content,
            ),
            "bg_content",
        ).pack(side="left")

        # Filter bar
        fbar = self._reg_frame(tk.Frame(page, bg=p.bg_content), "bg_content")
        fbar.pack(fill="x", pady=(0, 10))
        for code, lbl in (("ALL", "Tất cả"), ("SUCCESS", "Thành công"), ("WARNING", "Cảnh báo"), ("ERROR", "Lỗi")):
            btn = self._reg_fluent(
                FluentButton(
                    fbar,
                    p,
                    self.fonts,
                    self.animator,
                    text=lbl,
                    variant="accent" if code == "ALL" else "standard",
                    height=28,
                    padx=12,
                    command=lambda c=code: self._set_log_filter(c),
                    bg_surface=p.bg_content,
                ),
                "bg_content",
            )
            btn.pack(side="left", padx=(0, 6))
            self._log_filter_btns[code] = btn

        # Full-height Log Card
        log_card = self._reg_fluent(
            FluentCard(page, p, radius=6, padx=12, pady=12, bg_outer=p.bg_content, expand_body=True),
            "bg_content",
        )
        log_card.pack(fill="both", expand=True)

        self._log_box = tk.Frame(log_card.body, bg=p.log_bg, highlightbackground=p.card_border, highlightthickness=1)
        self._log_box.pack(fill="both", expand=True)

        self._log_scrollbar = tk.Scrollbar(
            self._log_box,
            bg=p.scrollbar_thumb,
            troughcolor=p.scrollbar_track,
            activebackground=p.scrollbar_thumb_hover,
            relief="flat",
            bd=0,
            width=10,
        )
        self._log_scrollbar.pack(side="right", fill="y")

        self._log_text = tk.Text(
            self._log_box,
            bg=p.log_bg,
            fg=p.text_primary,
            font=self.fonts.mono,
            relief="flat",
            wrap="word",
            state="disabled",
            padx=12,
            pady=10,
            insertbackground=p.text_primary,
            yscrollcommand=self._log_scrollbar.set,
        )
        self._log_text.pack(side="left", fill="both", expand=True)
        self._log_scrollbar.configure(command=self._log_text.yview)

        self._log_text.tag_configure("INFO", foreground=p.log_info)
        self._log_text.tag_configure("SUCCESS", foreground=p.log_success)
        self._log_text.tag_configure("WARNING", foreground=p.log_warning)
        self._log_text.tag_configure("ERROR", foreground=p.log_error)

    # --- Page 6: Giao diện & Hệ thống ---

    def _build_page_appearance(self) -> None:
        p = self.palette
        body = self._create_scrollable_page(
            "appearance",
            "Giao diện & Hệ thống",
            "Tùy chỉnh chế độ Sáng/Tối theo chuẩn Windows 11, hiệu ứng chuyển động và quản trị.",
        )

        self._section_heading(body, "Chế độ màu sắc", pady=(0, 6))

        theme_card = self._reg_fluent(FluentCard(body, p, radius=6, padx=18, pady=16, bg_outer=p.bg_content), "bg_content")
        theme_card.pack(fill="x", pady=(0, 10))
        self._reg_label(
            tk.Label(theme_card.body, text="Chọn giao diện hiển thị", font=self.fonts.body_strong, fg=p.text_primary, bg=p.card_bg, anchor="w"),
            "card_bg",
            "text_primary",
        ).pack(fill="x", pady=(0, 2))
        self._reg_label(
            tk.Label(
                theme_card.body,
                text="Tự động đồng bộ theo Windows Settings hoặc chọn cố định Sáng / Tối.",
                font=self.fonts.caption,
                fg=p.text_secondary,
                bg=p.card_bg,
                anchor="w",
            ),
            "card_bg",
            "text_secondary",
        ).pack(fill="x", pady=(0, 12))

        cards_row = self._reg_frame(tk.Frame(theme_card.body, bg=p.card_bg), "card_bg")
        cards_row.pack(anchor="w")

        for mode_val, label in (("system", "Theo hệ thống Windows"), ("light", "Chế độ Sáng"), ("dark", "Chế độ Tối")):
            tc = FluentThemePreviewCard(
                cards_row,
                p,
                self.fonts,
                self.animator,
                mode_value=mode_val,
                label=label,
                selected=(self.prefs.theme_mode == mode_val),
                on_select=lambda m: self.set_theme_mode(m, animate=True),
            )
            tc.pack(side="left", padx=(0, 12))
            self._theme_cards[mode_val] = tc

        self._section_heading(body, "Chuyển động & Trải nghiệm")

        anim_card = self._reg_fluent(
            FluentSettingsCard(
                body,
                p,
                self.fonts,
                title="Hiệu ứng chuyển động mượt mà",
                description="Bật hoạt ảnh chuyển trang, công tắc trượt, chỉ báo menu và mô phỏng tỉ lệ màn hình.",
                icon=ICONS["appearance"],
                bg_outer=p.bg_content,
            ),
            "bg_content",
        )
        anim_card.pack(fill="x", pady=(0, 6))
        self._reg_fluent(
            FluentToggleSwitch(
                anim_card.control_frame,
                p,
                self.fonts,
                self.animator,
                variable=self.var_animations,
                command=self._on_animations_toggled,
                bg_surface=p.card_bg,
            ),
            "card_bg",
        ).pack(side="right")

        self._section_heading(body, "Quyền quản trị & Khôi phục khẩn cấp")

        admin_card = self._reg_fluent(
            FluentSettingsCard(
                body,
                p,
                self.fonts,
                title="Quyền Administrator & Phím tắt khẩn cấp",
                description="Cần quyền Admin để bật/tắt PnP Monitor Driver. Nhấn Ctrl+Shift+F12 bất kỳ lúc nào để khôi phục.",
                icon=ICONS["shield"],
                bg_outer=p.bg_content,
            ),
            "bg_content",
        )
        admin_card.pack(fill="x", pady=(0, 6))
        self._appearance_admin_btn = self._reg_fluent(
            FluentButton(
                admin_card.control_frame,
                p,
                self.fonts,
                self.animator,
                text="Khôi phục khẩn cấp",
                icon=ICONS["restore"],
                command=self._emergency_restore,
                bg_surface=p.card_bg,
            ),
            "card_bg",
        )
        self._appearance_admin_btn.pack(side="right")

        reset_card = self._reg_fluent(
            FluentSettingsCard(
                body,
                p,
                self.fonts,
                title="Đặt lại toàn bộ cài đặt",
                description="Đưa tất cả tùy chọn bước, preset tùy chỉnh và cấu hình hiển thị về mặc định.",
                icon=ICONS["reset"],
                bg_outer=p.bg_content,
            ),
            "bg_content",
        )
        reset_card.pack(fill="x", pady=(0, 6))
        self._reg_fluent(
            FluentButton(
                reset_card.control_frame,
                p,
                self.fonts,
                self.animator,
                text="Đặt lại mặc định",
                command=self._reset_preferences,
                bg_surface=p.card_bg,
            ),
            "card_bg",
        ).pack(side="right")

    # --- Visual State Updaters ---

    def _update_admin_visuals(self) -> None:
        if not hasattr(self, "_admin_badge"):
            return
        if is_admin():
            self._admin_btn.pack_forget()
            self._admin_badge.set_status("done", "Administrator")
            if not self._admin_badge.winfo_manager():
                self._admin_badge.pack(side="left", pady=(6, 0))
        else:
            self._admin_badge.pack_forget()
            if not self._admin_btn.winfo_manager():
                self._admin_btn.pack(side="left", pady=(4, 0))

    def _update_home_infobar(self) -> None:
        if not hasattr(self, "_home_infobar"):
            return
        mon = self._selected_monitor()
        msg_title, msg_body, sev = "", "", "info"
        if not is_admin() and self.var_step_mon_driver.get():
            sev = "warning"
            msg_title = "Chưa có quyền Administrator"
            msg_body = "Bước tắt Monitor Driver cần quyền Admin. Hãy bấm 'Cấp quyền Admin' trước khi kích hoạt."
        elif mon and not mon.is_nvidia_gpu:
            sev = "warning"
            msg_title = "Màn hình không kết nối trực tiếp GPU NVIDIA"
            msg_body = f"{mon.friendly_name} đang chạy qua {mon.adapter_name}. Chuyển MUX Switch sang NVIDIA GPU only nếu dùng laptop."

        if msg_title:
            self._home_infobar.set_content(sev, msg_title, msg_body)
            if not self._home_infobar_visible:
                self._home_infobar.pack(fill="x", pady=(0, 10), after=self._home_infobar.master.winfo_children()[1])
                self._home_infobar_visible = True
        elif self._home_infobar_visible:
            self._home_infobar.pack_forget()
            self._home_infobar_visible = False

    def _on_animations_toggled(self) -> None:
        enabled = bool(self.var_animations.get())
        self.animator.set_enabled(enabled)
        self._persist_preferences()

    # --- Logic & Event Handlers ---

    def _selected_monitor(self) -> Optional[MonitorInfo]:
        idx = self._mon_combo.current()
        if 0 <= idx < len(self.monitors):
            return self.monitors[idx]
        return None

    def _refresh_monitors(self, apply_saved_prefs: bool = False) -> None:
        prev_device = (
            self.prefs.selected_device_name
            if apply_saved_prefs
            else (self._selected_monitor().device_name if self._selected_monitor() else "")
        )
        self.monitors = enumerate_monitors()
        if not self.monitors:
            self.logger.error("Không tìm thấy màn hình nào đang hoạt động.")
            return

        labels = [m.display_label for m in self.monitors]
        self._mon_combo["values"] = labels

        target_idx = 0
        if prev_device:
            for i, m in enumerate(self.monitors):
                if m.device_name == prev_device:
                    target_idx = i
                    break
        self._mon_combo.current(target_idx)
        self._on_monitor_changed(preserve_custom=True, apply_saved_prefs=apply_saved_prefs)
        self.logger.info(f"Đã nhận diện {len(self.monitors)} màn hình.")

    def _on_monitor_changed(self, preserve_custom: bool = False, apply_saved_prefs: bool = False) -> None:
        mon = self._selected_monitor()
        if not mon:
            return

        nv_modes = (
            self.orchestrator.nvidia.list_custom_displays(mon.device_name)
            if mon.is_nvidia_gpu
            else []
        )
        self.presets = generate_stretched_presets(
            mon.native_width,
            mon.native_height,
            self.prefs.custom_presets,
            nvidia_modes=nv_modes,
        )
        self._preset_combo["values"] = [p.label for p in self.presets]

        if apply_saved_prefs and self.prefs.target_width > 0 and self.prefs.target_height > 0:
            self.var_custom_w.set(str(self.prefs.target_width))
            self.var_custom_h.set(str(self.prefs.target_height))
            matched = next(
                (i for i, p in enumerate(self.presets) if p.width == self.prefs.target_width and p.height == self.prefs.target_height),
                -1,
            )
            if matched >= 0:
                self._preset_combo.current(matched)
            elif self.presets:
                self._preset_combo.set(f"{self.prefs.target_width}x{self.prefs.target_height} (Tùy chỉnh)")
        elif not preserve_custom and self.presets:
            self._preset_combo.current(0)
            self._on_preset_changed()

        max_to = mon.max_safe_hz if self.var_enforce_safe_hz.get() else 540
        self._hz_spin.configure(to=max_to)
        if self.var_auto_max_hz.get():
            self.var_target_hz.set(mon.max_safe_hz)
        elif apply_saved_prefs and 60 <= self.prefs.target_hz <= max_to:
            self.var_target_hz.set(self.prefs.target_hz)
        elif not preserve_custom or self.var_target_hz.get() > max_to:
            self.var_target_hz.set(mon.max_safe_hz)

        self.var_max_hz_label.set(f"Max an toàn: {mon.max_safe_hz}Hz (EDID)")
        self._redraw_preview(animate=not apply_saved_prefs)
        self._update_home_infobar()
        self._persist_preferences()

        if not mon.is_nvidia_gpu:
            self.logger.warning(
                f"Lưu ý: {mon.friendly_name} đang kết nối qua {mon.adapter_name}. "
                "Nếu đây là laptop Optimus không có MUX Switch, NVIDIA Custom Resolution có thể không khả dụng."
            )

    def _on_auto_max_hz_toggled(self) -> None:
        if self.var_auto_max_hz.get():
            self._scan_and_apply_max_hz(rescan=False)
        self._persist_preferences()

    def _scan_and_apply_max_hz(self, rescan: bool = True) -> None:
        if rescan:
            self._refresh_monitors(apply_saved_prefs=False)
        mon = self._selected_monitor()
        if not mon:
            return
        rates = get_supported_refresh_rates(mon)
        self.var_target_hz.set(mon.max_safe_hz)
        self._redraw_preview()
        self._persist_preferences()
        rates_str = ", ".join(f"{r}Hz" for r in rates) if rates else f"{mon.max_safe_hz}Hz"
        self.logger.success(
            f"Đã quét tần số quét an toàn (không OC) trên {mon.friendly_name}: [{rates_str}] -> Chọn cao nhất: {mon.max_safe_hz}Hz."
        )

    def _on_preset_changed(self) -> None:
        idx = self._preset_combo.current()
        if 0 <= idx < len(self.presets):
            p = self.presets[idx]
            self.var_custom_w.set(str(p.width))
            self.var_custom_h.set(str(p.height))
            self._redraw_preview(animate=True)
            self._persist_preferences()

    def _on_custom_dim_changed(self) -> None:
        self._redraw_preview(animate=True)
        self._persist_preferences()

    def _on_safe_hz_toggled(self) -> None:
        mon = self._selected_monitor()
        if mon:
            max_to = mon.max_safe_hz if self.var_enforce_safe_hz.get() else 540
            self._hz_spin.configure(to=max_to)
            try:
                if self.var_enforce_safe_hz.get() and self.var_target_hz.get() > mon.max_safe_hz:
                    self.var_target_hz.set(mon.max_safe_hz)
            except (tk.TclError, ValueError):
                self.var_target_hz.set(mon.max_safe_hz)
        self._redraw_preview()
        self._persist_preferences()

    def _save_custom_preset(self) -> None:
        try:
            w = int(self.var_custom_w.get())
            h = int(self.var_custom_h.get())
        except ValueError:
            messagebox.showerror("Lỗi", "Nhập chiều rộng và chiều cao hợp lệ trước khi lưu preset.")
            return
        if w < 640 or h < 480:
            messagebox.showerror("Lỗi", "Độ phân giải tối thiểu là 640x480.")
            return

        self.prefs.custom_presets = [
            p for p in self.prefs.custom_presets if not (int(p.get("width", 0)) == w and int(p.get("height", 0)) == h)
        ]
        self.prefs.custom_presets.insert(0, {"name": f"Custom {w}x{h}", "width": w, "height": h})
        self._persist_preferences()
        mon = self._selected_monitor()
        if mon:
            self.presets = generate_stretched_presets(mon.native_width, mon.native_height, self.prefs.custom_presets)
            self._preset_combo["values"] = [p.label for p in self.presets]
            self._preset_combo.current(0)
        self.logger.success(f"Đã lưu preset tùy chỉnh {w}x{h}.")

    def _sync_nvidia_profiles(self) -> None:
        mon = self._selected_monitor()
        if not mon:
            self.logger.error("Chưa chọn màn hình để đồng bộ profile NVIDIA.")
            return
        if not mon.is_nvidia_gpu:
            self.logger.warning(f"Màn hình {mon.friendly_name} không nối trực tiếp GPU NVIDIA.")
            return
        nv_modes = self.orchestrator.nvidia.list_custom_displays(mon.device_name)
        self.presets = generate_stretched_presets(
            mon.native_width,
            mon.native_height,
            self.prefs.custom_presets,
            nvidia_modes=nv_modes,
        )
        self._preset_combo["values"] = [p.label for p in self.presets]
        if nv_modes:
            self._preset_combo.current(0)
            self._on_preset_changed()
            found_str = ", ".join(f"{m.width}x{m.height}@{m.refresh_hz}Hz" for m in nv_modes)
            self.logger.success(f"Đã cập nhật {len(nv_modes)} profile từ NVIDIA: {found_str}")
        else:
            self.logger.info("Không tìm thấy Custom Resolution nào đã lưu trong NVIDIA Control Panel.")

    def _delete_custom_preset(self) -> None:
        idx = self._preset_combo.current()
        if not (0 <= idx < len(self.presets)):
            return
        p = self.presets[idx]
        if not p.is_custom:
            messagebox.showinfo("Thông báo", "Chỉ có thể xóa các preset do người dùng tự lưu.")
            return
        self.prefs.custom_presets = [
            item for item in self.prefs.custom_presets
            if not (int(item.get("width", 0)) == p.width and int(item.get("height", 0)) == p.height)
        ]
        self._persist_preferences()
        self._on_monitor_changed(preserve_custom=False)
        self.logger.info(f"Đã xóa preset tùy chỉnh {p.width}x{p.height}.")

    def _redraw_preview(self, animate: bool = True) -> None:
        mon = self._selected_monitor()
        nat_w = mon.native_width if mon else 1920
        nat_h = mon.native_height if mon else 1080
        try:
            hz = int(self.var_target_hz.get())
        except (tk.TclError, ValueError):
            hz = mon.max_safe_hz if mon else 60
        try:
            tgt_w = max(320, int(self.var_custom_w.get()))
            tgt_h = max(240, int(self.var_custom_h.get()))
        except (tk.TclError, ValueError):
            tgt_w, tgt_h = 1440, 1080

        if hasattr(self, "_preview_home"):
            self._preview_home.set_geometry(nat_w, nat_h, tgt_w, tgt_h, hz, active=self.is_stretched_active, animate=animate)
        if hasattr(self, "_preview_display"):
            self._preview_display.set_geometry(nat_w, nat_h, tgt_w, tgt_h, hz, active=self.is_stretched_active, animate=animate)

        nat_aspect = nat_w / nat_h
        tgt_aspect = tgt_w / tgt_h
        if hasattr(self, "_preview_meta"):
            self._preview_meta.configure(
                text=f"Gốc: {nat_w}×{nat_h} ({nat_aspect:.2f}:1)  →  Mục tiêu: {tgt_w}×{tgt_h} @ {hz}Hz ({tgt_aspect:.2f}:1)"
            )
        if hasattr(self, "_hero_summary"):
            mon_name = mon.friendly_name if mon else "Chưa nhận diện màn hình"
            self._hero_summary.configure(text=f"{mon_name}  |  Mục tiêu: {tgt_w}×{tgt_h} @ {hz} Hz")
        if hasattr(self, "_quick_display_card"):
            mon_name = mon.friendly_name if mon else "Chưa chọn"
            self._quick_display_card.set_text(
                description=f"{mon_name} ({nat_w}×{nat_h}) → {tgt_w}×{tgt_h} @ {hz} Hz"
            )

    def _browse_valorant_dir(self) -> None:
        chosen = filedialog.askdirectory(title="Chọn thư mục VALORANT\\Saved\\Config hoặc WindowsClient")
        if chosen:
            self.var_custom_val_dir.set(chosen)
            self._refresh_valorant_profiles()
            self._persist_preferences()

    def _refresh_valorant_profiles(self) -> None:
        custom_dir = self.var_custom_val_dir.get().strip()
        self._valorant_profiles = find_valorant_profiles(
            custom_dir, aliases=self.prefs.valorant_profile_aliases
        )
        options = ["Tất cả tài khoản"] + [p.display_label for p in self._valorant_profiles]
        self._val_profile_combo["values"] = options

        saved_sel = self.prefs.steps.selected_valorant_profiles
        matched_label = "Tất cả tài khoản"
        if saved_sel:
            for p in self._valorant_profiles:
                if p.profile_id == saved_sel[0]:
                    matched_label = p.display_label
                    break
        self.var_val_profile_filter.set(matched_label)

        if not self._valorant_profiles:
            self._val_infobar.set_content(
                "warning",
                "Chưa tìm thấy GameUserSettings.ini",
                "Hãy mở game ít nhất 1 lần hoặc bấm 'Chọn thư mục...' bên dưới.",
            )
        else:
            preview = ", ".join(
                p.alias if p.alias else f"{p.profile_id[:10]}...({p.last_modified})"
                for p in self._valorant_profiles
            )
            self._val_infobar.set_content(
                "success",
                f"Đã tìm thấy {len(self._valorant_profiles)} profile",
                f"Mới nhất trước: {preview}",
            )

    def _selected_valorant_profile_obj(self) -> Optional[ValorantProfileInfo]:
        idx = self._val_profile_combo.current()
        if idx > 0 and (idx - 1) < len(self._valorant_profiles):
            return self._valorant_profiles[idx - 1]
        return None

    def _rename_valorant_profile(self) -> None:
        prof = self._selected_valorant_profile_obj()
        if not prof:
            if not self._valorant_profiles:
                messagebox.showinfo("Thông báo", "Chưa phát hiện profile Valorant nào để đặt tên.")
                return
            prof = self._valorant_profiles[0]

        new_name = simpledialog.askstring(
            "Đặt tên tài khoản Valorant",
            f"Nhập tên gợi nhớ (VD: Main#VN) cho profile:\n{prof.profile_id}\n(Chơi gần nhất: {prof.last_modified or 'N/A'})",
            initialvalue=prof.alias,
            parent=self,
        )
        if new_name is None:
            return
        cleaned = new_name.strip()
        if cleaned:
            self.prefs.valorant_profile_aliases[prof.profile_id] = cleaned
            self.logger.success(f"Đã đặt tên profile {prof.profile_id[:10]}... -> {cleaned}")
        else:
            self.prefs.valorant_profile_aliases.pop(prof.profile_id, None)
            self.logger.info(f"Đã xóa tên gợi nhớ của profile {prof.profile_id[:10]}...")

        self.prefs.steps.selected_valorant_profiles = [prof.profile_id]
        self._refresh_valorant_profiles()
        self._persist_preferences()

    def _collect_settings(self) -> StepSettings:
        try:
            timeout_sec = max(5, min(60, int(self.var_confirm_seconds.get())))
        except (tk.TclError, ValueError):
            timeout_sec = 15

        prof = self._selected_valorant_profile_obj()
        selected_profiles = [prof.profile_id] if prof else []
        performer = "display" if "Display" in self.var_scaling_performer.get() else "gpu"
        mode_str = self.var_val_display_mode.get()
        val_mode = 0 if "(0)" in mode_str else (2 if "(2)" in mode_str else 1)

        return StepSettings(
            create_nvidia_profile=self.var_step_nvidia_res.get(),
            enforce_safe_max_hz=self.var_enforce_safe_hz.get(),
            set_nvidia_fullscreen_scaling=self.var_step_nvidia_scale.get(),
            scaling_performer=performer,
            disable_monitor_driver=self.var_step_mon_driver.get(),
            configure_valorant_ini=self.var_step_valorant_ini.get(),
            valorant_fullscreen_mode=val_mode,
            set_windows_resolution=self.var_step_win_res.get(),
            configure_mouse_precision=self.var_step_mouse_accel.get(),
            enhance_pointer_precision=(self.var_enhance_pointer_precision.get() == "Bật"),
            require_confirm_timeout=self.var_confirm_timeout.get(),
            confirm_timeout_seconds=timeout_sec,
            auto_watch_valorant=self.var_auto_watch.get(),
            test_mode_before_apply=self.var_test_mode.get(),
            custom_valorant_config_dir=self.var_custom_val_dir.get().strip(),
            selected_valorant_profiles=selected_profiles,
        )

    def _persist_preferences(self) -> None:
        if self._restoring_prefs:
            return
        mon = self._selected_monitor()
        try:
            w = int(self.var_custom_w.get())
            h = int(self.var_custom_h.get())
        except (tk.TclError, ValueError):
            w, h = self.prefs.target_width, self.prefs.target_height
        try:
            hz = int(self.var_target_hz.get())
        except (tk.TclError, ValueError):
            hz = self.prefs.target_hz

        self.prefs.selected_device_name = mon.device_name if mon else self.prefs.selected_device_name
        self.prefs.target_width = w
        self.prefs.target_height = h
        self.prefs.target_hz = hz
        self.prefs.auto_max_safe_hz = self.var_auto_max_hz.get()
        self.prefs.animations_enabled = self.var_animations.get()
        self.prefs.steps = self._collect_settings()
        try:
            save_preferences(self.prefs)
        except Exception:
            pass

    def _reset_preferences(self) -> None:
        if not messagebox.askyesno("Xác nhận", "Đưa tất cả cài đặt và preset tùy chỉnh về mặc định?"):
            return
        self.prefs = UserPreferences()
        self._restoring_prefs = True
        st = self.prefs.steps
        self.var_step_nvidia_res.set(st.create_nvidia_profile)
        self.var_step_nvidia_scale.set(st.set_nvidia_fullscreen_scaling)
        self.var_step_mon_driver.set(st.disable_monitor_driver)
        self.var_step_valorant_ini.set(st.configure_valorant_ini)
        self.var_step_win_res.set(st.set_windows_resolution)
        self.var_step_mouse_accel.set(st.configure_mouse_precision)
        self.var_enhance_pointer_precision.set("Tắt (Khuyên dùng cho FPS)")
        self.var_confirm_timeout.set(st.require_confirm_timeout)
        self.var_confirm_seconds.set(st.confirm_timeout_seconds)
        self.var_test_mode.set(st.test_mode_before_apply)
        self.var_enforce_safe_hz.set(st.enforce_safe_max_hz)
        self.var_auto_max_hz.set(self.prefs.auto_max_safe_hz)
        self.var_scaling_performer.set("GPU (Full-screen Stretched)")
        self.var_auto_watch.set(st.auto_watch_valorant)
        self.var_custom_val_dir.set("")
        self.var_val_display_mode.set("Windowed Fullscreen (1 - Khuyên dùng)")
        self.var_animations.set(self.prefs.animations_enabled)
        self.animator.set_enabled(self.prefs.animations_enabled)
        self._watcher.stop()
        self._restoring_prefs = False
        self.set_theme_mode(self.prefs.theme_mode, animate=True)
        self._refresh_monitors(apply_saved_prefs=False)
        self._refresh_valorant_profiles()
        self._persist_preferences()
        self.logger.info("Đã khôi phục cài đặt ứng dụng về mặc định.")

    def _apply_scaling_now(self) -> None:
        from core.display_win32 import (
            DISPLAYCONFIG_SCALING_ASPECTRATIOPRESERVED,
            DISPLAYCONFIG_SCALING_STRETCHED,
            set_display_scaling,
        )

        mon = self._selected_monitor()
        if not mon:
            self.logger.error("Chưa chọn màn hình mục tiêu để đổi Scaling.")
            return
        performer = "display" if "Display" in self.var_scaling_performer.get() else "gpu"
        target_ccd = (
            DISPLAYCONFIG_SCALING_STRETCHED
            if performer == "gpu"
            else DISPLAYCONFIG_SCALING_ASPECTRATIOPRESERVED
        )
        ok_ccd, msg_ccd = set_display_scaling(mon.device_name, target_ccd)
        ok_nv, msg_nv = self.orchestrator.nvidia.set_fullscreen_gpu_scaling(mon.device_name, performer=performer)
        if ok_ccd:
            self.logger.success(msg_ccd)
        else:
            self.logger.error(msg_ccd)
        if ok_nv:
            self.logger.info(msg_nv)
        else:
            self.logger.warning(msg_nv)
        self._persist_preferences()

    def _apply_mouse_precision_now(self) -> None:
        from core.mouse_settings import set_enhance_pointer_precision

        enabled = self.var_enhance_pointer_precision.get() == "Bật"
        ok, msg = set_enhance_pointer_precision(enabled)
        if ok:
            self.logger.success(msg)
            self._update_step_badge("mouse_accel", "done", "Bật" if enabled else "Tắt (Raw)")
        else:
            self.logger.error(msg)
            self._update_step_badge("mouse_accel", "error", "Lỗi")
        self._persist_preferences()

    def _handle_tk_exception(self, exc_type, exc_value, exc_tb) -> None:
        self.logger.exception("Lỗi giao diện (UI Exception)", exc_value)

    def _create_nvidia_profile_now(self) -> None:
        if self._busy:
            self.logger.warning("Đang có tác vụ khác đang chạy, vui lòng chờ.")
            return
        mon = self._selected_monitor()
        if not mon:
            messagebox.showerror("Lỗi", "Chưa chọn màn hình mục tiêu.")
            return
        try:
            tgt_w = int(self.var_custom_w.get())
            tgt_h = int(self.var_custom_h.get())
            tgt_hz = int(self.var_target_hz.get())
        except (tk.TclError, ValueError):
            messagebox.showerror("Lỗi", "Độ phân giải hoặc tần số quét không hợp lệ.")
            return

        if tgt_w < 640 or tgt_h < 480:
            messagebox.showerror("Lỗi", "Độ phân giải tối thiểu là 640x480.")
            return

        if self.var_enforce_safe_hz.get() and tgt_hz > mon.max_safe_hz:
            tgt_hz = mon.max_safe_hz
            self.var_target_hz.set(tgt_hz)

        if not mon.is_nvidia_gpu:
            self.logger.warning(
                f"Không thể tạo profile NVIDIA trên {mon.friendly_name} vì đang chạy qua {mon.adapter_name} (Optimus/iGPU)."
            )
            messagebox.showwarning(
                "Không kết nối trực tiếp NVIDIA",
                f"Màn hình {mon.friendly_name} đang nối qua {mon.adapter_name}.\n"
                "Hãy chuyển MUX Switch sang NVIDIA GPU only trước khi tạo profile.",
            )
            return

        self._set_busy(True)
        self._create_nv_btn.configure(state="disabled")
        self._update_step_badge("nvidia_res", "running", "Đang tạo profile...")
        self.logger.info(f"Đang tạo profile NVIDIA riêng lẻ: {tgt_w}x{tgt_h} @ {tgt_hz}Hz trên {mon.friendly_name}...")

        def worker() -> None:
            ok, msg = self.orchestrator.nvidia.ensure_custom_resolution(
                mon.device_name, tgt_w, tgt_h, tgt_hz, mon.max_safe_hz
            )
            self.after(0, lambda: self._on_create_nv_finished(ok, msg, tgt_w, tgt_h, tgt_hz))

        threading.Thread(target=worker, daemon=True).start()

    def _on_create_nv_finished(self, ok: bool, msg: str, tgt_w: int, tgt_h: int, tgt_hz: int) -> None:
        self._set_busy(False)
        self._create_nv_btn.configure(state="normal")
        if ok:
            self.logger.success(msg)
            self._update_step_badge("nvidia_res", "done", f"{tgt_w}x{tgt_h}@{tgt_hz}Hz")
        else:
            self.logger.warning(msg)
            self._update_step_badge("nvidia_res", "warning", "Thất bại")

    def _run_diagnostics(self) -> None:
        mon = self._selected_monitor()
        if not mon:
            self.logger.error("Không có màn hình nào được chọn để kiểm tra.")
            return
        try:
            tgt_w = int(self.var_custom_w.get())
            tgt_h = int(self.var_custom_h.get())
            tgt_hz = int(self.var_target_hz.get())
        except (tk.TclError, ValueError):
            self.logger.error("Độ phân giải hoặc Hz nhập vào không hợp lệ.")
            return

        settings = self._collect_settings()
        self.logger.info("--- Bắt đầu kiểm tra hệ thống (Pre-flight Dry Run) ---")
        self._navigate_to("logs", animate=True)

        def worker() -> None:
            checks = self.orchestrator.run_preflight_diagnostics(mon, tgt_w, tgt_h, tgt_hz, settings)
            for lvl, msg in checks:
                if lvl == "SUCCESS":
                    self.logger.success(msg)
                elif lvl == "WARNING":
                    self.logger.warning(msg)
                elif lvl == "ERROR":
                    self.logger.error(msg)
                else:
                    self.logger.info(msg)
            self.logger.info("--- Kết thúc kiểm tra hệ thống ---")

        threading.Thread(target=worker, daemon=True).start()

    def _update_step_badge(self, key: str, status: str, detail: str = "") -> None:
        for badge in self._step_badges.get(key, []):
            badge.set_status(status, detail)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        state = "disabled" if busy else "normal"
        self._toggle_btn.configure(state=state)
        if busy:
            self._hero_progress.start_indeterminate()
        else:
            self._hero_progress.stop()

    def _set_active_visual(self, active: bool) -> None:
        self.is_stretched_active = active
        if active:
            self._status_dot.configure(fg=self.palette.success_fg)
            self._status_text.configure(text="Đang bật True Stretched")
            self._toggle_btn.configure(text="Khôi phục màn hình gốc", icon=ICONS["restore"], variant="standard")
        else:
            self._status_dot.configure(fg=self.palette.text_tertiary)
            self._status_text.configure(text="Màn hình gốc (Native)")
            self._toggle_btn.configure(text="Bật True Stretched", icon=ICONS["play"], variant="accent")
        self._redraw_preview(animate=True)

    def _on_toggle_clicked(self) -> None:
        if self._busy:
            return
        if self.is_stretched_active:
            self._run_restore()
        else:
            self._run_activate()

    def _run_activate(self) -> None:
        mon = self._selected_monitor()
        if not mon:
            messagebox.showerror("Lỗi", "Chưa chọn màn hình mục tiêu.")
            return

        try:
            tgt_w = int(self.var_custom_w.get())
            tgt_h = int(self.var_custom_h.get())
            tgt_hz = int(self.var_target_hz.get())
        except (tk.TclError, ValueError):
            messagebox.showerror("Lỗi", "Độ phân giải hoặc tần số quét không hợp lệ.")
            return

        settings = self._collect_settings()
        self._persist_preferences()

        if settings.disable_monitor_driver and not is_admin():
            if messagebox.askyesno(
                "Cần quyền Administrator",
                "Bước tắt Monitor Driver yêu cầu quyền Administrator.\nBạn có muốn khởi động lại ứng dụng với quyền Admin không?",
            ):
                self._request_admin()
            return

        self._set_busy(True)

        def worker() -> None:
            ok = self.orchestrator.activate(
                mon,
                tgt_w,
                tgt_h,
                tgt_hz,
                settings,
                on_step=lambda k, s, d: self.after(0, self._update_step_badge, k, s, d),
            )
            self.after(0, lambda: self._on_activate_finished(ok, f"{tgt_w}×{tgt_h}@{tgt_hz}Hz", settings))

        threading.Thread(target=worker, daemon=True).start()

    def _on_activate_finished(self, ok: bool, res_label: str, settings: StepSettings) -> None:
        self._set_busy(False)
        if not ok:
            self._set_active_visual(False)
            return

        self._set_active_visual(True)
        if settings.require_confirm_timeout:
            ConfirmRollbackDialog(
                self,
                self.palette,
                self.fonts,
                self.animator,
                settings.confirm_timeout_seconds,
                res_label,
                on_keep=lambda: self.logger.success("Người dùng đã xác nhận giữ cấu hình True Stretched."),
                on_revert=self._run_restore,
            )

    def _run_restore(self) -> None:
        if self._busy:
            return
        self._set_busy(True)

        def worker() -> None:
            ok = self.orchestrator.restore(
                on_step=lambda k, s, d: self.after(0, self._update_step_badge, k, s, d)
            )
            self.after(0, lambda: self._on_restore_finished(ok))

        threading.Thread(target=worker, daemon=True).start()

    def _on_restore_finished(self, ok: bool) -> None:
        self._set_busy(False)
        self._set_active_visual(False)
        if ok:
            self._refresh_monitors(apply_saved_prefs=False)

    def _emergency_restore(self) -> None:
        self.logger.warning("Kích hoạt khôi phục khẩn cấp!")
        self._run_restore()

    def _on_hotkey_status(self, ok: bool, label: str) -> None:
        if ok:
            self.var_hotkey_label.set(label)
            self._hotkey_pill.set_status("info", label)
        else:
            self.var_hotkey_label.set("Phím tắt không khả dụng")
            self._hotkey_pill.set_status("warning", "Phím tắt bận")
            self.logger.warning("Không thể đăng ký phím tắt toàn cục (Ctrl+Shift+F12 / Ctrl+Alt+F12 đã bị chiếm).")

    def _on_auto_watch_toggled(self) -> None:
        if self.var_auto_watch.get():
            self._watcher.start()
            self.logger.info("Đã bật Auto-Watch: Tự động kích hoạt khi Valorant mở và khôi phục khi thoát.")
        else:
            self._watcher.stop()
            self.logger.info("Đã tắt Auto-Watch.")
        self._persist_preferences()

    def _on_watcher_started(self) -> None:
        if not self.is_stretched_active and not self._busy:
            self.logger.info("Phát hiện Valorant khởi chạy — tự động bật True Stretched.")
            self._run_activate()

    def _on_watcher_stopped(self) -> None:
        if self.is_stretched_active and not self._busy:
            self.logger.info("Phát hiện Valorant đã thoát — tự động khôi phục màn hình gốc.")
            self._run_restore()

    def _check_pending_recovery(self) -> None:
        if has_pending_recovery():
            b = load_backup()
            info = f"{b.original_width}x{b.original_height}@{b.original_hz}Hz" if b else "ban đầu"
            if messagebox.askyesno(
                "Phát hiện phiên trước chưa khôi phục",
                f"Phiên làm việc trước có thể đã thoát đột ngột khi đang bật True Stretched.\n"
                f"Bạn có muốn khôi phục ngay về trạng thái {info} không?",
            ):
                self._run_restore()
            else:
                self._set_active_visual(True)

    def _request_admin(self) -> None:
        self._persist_preferences()
        if relaunch_as_admin():
            self._watcher.stop()
            self._hotkey.stop()
            self.logger.close()
            self.destroy()
        else:
            messagebox.showerror("Lỗi UAC", "Không thể nâng quyền Administrator.")

    # --- Logs & Filtering ---

    def _set_log_filter(self, code: str) -> None:
        self._log_filter = code
        for k, btn in self._log_filter_btns.items():
            btn.configure(variant="accent" if k == code else "standard")
        self._rerender_logs()

    def _matches_filter(self, level: str) -> bool:
        return self._log_filter == "ALL" or level == self._log_filter

    def _append_log_entry_to_widget(self, ts: str, level: str, msg: str, is_raw: bool) -> None:
        if not self._matches_filter(level):
            return
        self._log_text.configure(state="normal")
        if is_raw:
            self._log_text.insert("end", f"{msg}\n", level)
        else:
            self._log_text.insert("end", f"[{ts}] ", "INFO")
            self._log_text.insert("end", f"[{level}] ", level)
            self._log_text.insert("end", f"{msg}\n")
        self._log_text.see("end")
        self._log_text.configure(state="disabled")

    def _rerender_logs(self) -> None:
        self._log_text.configure(state="normal")
        self._log_text.delete("1.0", "end")
        for ts, level, msg, is_raw in self._log_entries:
            if not self._matches_filter(level):
                continue
            if is_raw:
                self._log_text.insert("end", f"{msg}\n", level)
            else:
                self._log_text.insert("end", f"[{ts}] ", "INFO")
                self._log_text.insert("end", f"[{level}] ", level)
                self._log_text.insert("end", f"{msg}\n")
        self._log_text.see("end")
        self._log_text.configure(state="disabled")

    def _poll_logs(self) -> None:
        try:
            if not self.winfo_exists():
                return
            while True:
                ts, level, msg = self.logger.ui_queue.get_nowait()
                self._log_entries.append((ts, level, msg, False))
                self._append_log_entry_to_widget(ts, level, msg, False)
                if hasattr(self, "_status_footer"):
                    self._status_footer.push_message(ts, level, msg, flash=True)
        except queue.Empty:
            pass
        except tk.TclError:
            return
        self._log_poll_after_id = self.after(120, self._poll_logs)

    @staticmethod
    def _parse_raw_log_line(raw: str, fallback_level: str) -> Tuple[str, str, str]:
        """Parse 'YYYY-MM-DD HH:MM:SS [LEVEL] message' into compact (HH:MM:SS, LEVEL, message)."""
        line = (raw or "").strip()
        ts = ""
        msg = line
        if len(line) >= 19 and line[4] == "-" and line[7] == "-" and line[10] == " ":
            ts = line[11:19]
            rest = line[20:].strip()
            if rest.startswith("[") and "]" in rest:
                msg = rest.split("]", 1)[1].strip()
            else:
                msg = rest
        return (ts, fallback_level, msg)

    def _load_existing_logs(self) -> None:
        lines = self.logger.read_all_logs()
        if not lines:
            return
        recent: List[Tuple[str, str, str]] = []
        for line in lines:
            tag = "INFO"
            if "[SUCCESS]" in line:
                tag = "SUCCESS"
            elif "[WARNING]" in line:
                tag = "WARNING"
            elif "[ERROR]" in line:
                tag = "ERROR"
            self._log_entries.append(("", tag, line, True))
            recent.append(self._parse_raw_log_line(line, tag))
        self._log_entries.append(("", "INFO", "--- Phiên làm việc mới ---", True))
        self._rerender_logs()
        if hasattr(self, "_status_footer") and recent:
            self._status_footer.set_messages(recent[-2:])

    def _clear_log(self) -> None:
        if not messagebox.askyesno(
            "Xóa toàn bộ log",
            "Bạn có chắc muốn xóa toàn bộ nhật ký hiển thị và các file log cũ trên máy không?",
        ):
            return
        self._log_entries.clear()
        self._log_text.configure(state="normal")
        self._log_text.delete("1.0", "end")
        self._log_text.configure(state="disabled")
        if hasattr(self, "_status_footer"):
            self._status_footer.set_messages([])
        ok, msg = self.logger.clear_all_logs()
        if ok:
            self.logger.info(msg)
        else:
            self.logger.warning(msg)

    def _on_close(self) -> None:
        self._persist_preferences()
        if self.is_stretched_active:
            ans = messagebox.askyesnocancel(
                "Đang bật True Stretched",
                "Bạn có muốn khôi phục màn hình về trạng thái gốc trước khi thoát không?",
            )
            if ans is None:
                return
            if ans:
                self.orchestrator.restore()
        self._watcher.stop()
        self._hotkey.stop()
        self.logger.close()
        self.destroy()

    def destroy(self) -> None:
        try:
            self.unbind_all("<MouseWheel>")
        except Exception:
            pass
        for name in ("_mon_combo", "_preset_combo", "_scaling_combo", "_mouse_combo", "_val_profile_combo", "_val_mode_combo"):
            dd = getattr(self, name, None)
            if dd is not None and hasattr(dd, "close_popup"):
                try:
                    dd.close_popup()
                except Exception:
                    pass
        if self._resize_nav_after is not None:
            try:
                self.after_cancel(self._resize_nav_after)
            except tk.TclError:
                pass
            self._resize_nav_after = None
        if self._log_poll_after_id is not None:
            try:
                self.after_cancel(self._log_poll_after_id)
            except tk.TclError:
                pass
            self._log_poll_after_id = None
        try:
            self.animator.shutdown()
        except Exception:
            pass
        clear_cache(self)
        super().destroy()
