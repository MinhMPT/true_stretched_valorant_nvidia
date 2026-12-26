from __future__ import annotations

import math
import time
import tkinter as tk
import tkinter.font as tkfont
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from ui.animator import AnimationEngine, ease_out_cubic, ease_out_fluent, lerp, lerp_color
from ui.fluent_render import render_circle, render_pill, render_rounded_corners, render_rounded_rect
from ui.theme import ICONS, FontSet, ThemePalette, get_asset_path


def _parent_bg(widget: tk.Misc, fallback: str) -> str:
    try:
        return str(widget.master.cget("bg"))  # type: ignore[union-attr]
    except Exception:
        return fallback


def _measure_text(widget: tk.Misc, text: str, font_spec: Tuple) -> int:
    if not text:
        return 0
    try:
        f = tkfont.Font(root=widget.winfo_toplevel(), font=font_spec)
        return int(f.measure(text))
    except Exception:
        return int(len(text) * 7.5)


class FluentButton(tk.Canvas):
    """WinUI 3 style rounded button with smooth hover/press transitions and focus ring."""

    def __init__(
        self,
        master: tk.Misc,
        palette: ThemePalette,
        fonts: FontSet,
        animator: AnimationEngine,
        text: str = "",
        icon: str = "",
        variant: str = "standard",  # "accent" | "standard" | "subtle" | "danger"
        command: Optional[Callable[[], None]] = None,
        height: int = 32,
        radius: int = 5,
        padx: int = 14,
        min_width: int = 0,
        expand_x: bool = False,
        font: Optional[Tuple] = None,
        state: str = "normal",
        bg_surface: Optional[str] = None,
    ) -> None:
        self._palette = palette
        self._fonts = fonts
        self._animator = animator
        self._text = text
        self._icon = icon
        self._variant = variant
        self._command = command
        self._height = int(height)
        self._radius = int(radius)
        self._padx = int(padx)
        self._min_width = int(min_width)
        self._expand_x = expand_x
        self._font = font or fonts.body_strong
        self._state = state
        self._bg_surface = bg_surface
        self._anim_key = f"btn_{id(self)}"

        self._hover_t = 0.0
        self._pressed = False
        self._focused = False
        self._hovered = False
        self._img_ref = None
        self._drawn_size = (0, 0)

        init_bg = bg_surface or _parent_bg(master, palette.card_bg)
        init_w = self._compute_desired_width()

        super().__init__(
            master,
            width=init_w,
            height=self._height,
            bg=init_bg,
            highlightthickness=0,
            bd=0,
            takefocus=1 if state == "normal" else 0,
            cursor="hand2" if state == "normal" else "arrow",
        )

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<FocusIn>", self._on_focus_in)
        self.bind("<FocusOut>", self._on_focus_out)
        self.bind("<Return>", self._on_key_activate)
        self.bind("<space>", self._on_key_activate)
        self.bind("<Configure>", self._on_configure)

        self._redraw()

    def _compute_desired_width(self) -> int:
        tw = _measure_text(self, self._text, self._font) if self._text else 0
        iw = _measure_text(self, self._icon, self._fonts.icon_sm) if self._icon else 0
        gap = 7 if (tw and iw) else 0
        desired = tw + iw + gap + self._padx * 2
        return max(self._min_width, desired, self._height if not self._text else 48)

    def _colors_for_variant(self) -> Tuple[str, str, str, str, str, str]:
        """Return (fill, hover_fill, press_fill, border, fg, disabled_fg)."""
        p = self._palette
        if self._variant == "accent":
            return (p.accent, p.accent_hover, p.accent_pressed, p.accent, p.text_on_accent, p.text_disabled)
        if self._variant == "danger":
            return (p.danger_bg, p.danger_hover, p.danger_pressed, p.danger_bg, p.text_on_danger, p.text_disabled)
        if self._variant == "subtle":
            surf = self._bg_surface or _parent_bg(self, p.card_bg)
            return (surf, p.control_hover, p.control_pressed, "", p.text_primary, p.text_disabled)
        return (p.control_bg, p.control_hover, p.control_pressed, p.control_border, p.text_primary, p.text_disabled)

    def _surface_bg(self) -> str:
        return self._bg_surface or _parent_bg(self, self._palette.card_bg)

    def _on_configure(self, event: tk.Event) -> None:
        sz = (event.width, event.height)
        if sz != self._drawn_size and event.width > 4 and event.height > 4:
            self._redraw()

    def _on_enter(self, _e: tk.Event) -> None:
        if self._state != "normal":
            return
        self._hovered = True
        start = self._hover_t

        def frame(u: float) -> None:
            self._hover_t = lerp(start, 1.0, u)
            self._redraw()

        self._animator.animate(self._anim_key, 110, frame, easing=ease_out_fluent)

    def _on_leave(self, _e: tk.Event) -> None:
        self._hovered = False
        self._pressed = False
        start = self._hover_t

        def frame(u: float) -> None:
            self._hover_t = lerp(start, 0.0, u)
            self._redraw()

        self._animator.animate(self._anim_key, 150, frame, easing=ease_out_fluent)

    def _on_press(self, _e: tk.Event) -> None:
        if self._state != "normal":
            return
        self._pressed = True
        self._redraw()

    def _on_release(self, event: tk.Event) -> None:
        if self._state != "normal":
            self._pressed = False
            return
        was_pressed = self._pressed
        self._pressed = False
        self._redraw()
        if was_pressed and 0 <= event.x <= self.winfo_width() and 0 <= event.y <= self.winfo_height():
            if self._command:
                self._command()

    def _on_focus_in(self, _e: tk.Event) -> None:
        self._focused = True
        self._redraw()

    def _on_focus_out(self, _e: tk.Event) -> None:
        self._focused = False
        self._redraw()

    def _on_key_activate(self, _e: tk.Event) -> None:
        if self._state == "normal" and self._command:
            self._command()

    def _redraw(self) -> None:
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return

        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 2:
            w = self._compute_desired_width()
        if h <= 2:
            h = self._height
        self._drawn_size = (w, h)

        surf_bg = self._surface_bg()
        try:
            super().configure(bg=surf_bg)
        except tk.TclError:
            return

        base_fill, hover_fill, press_fill, border, fg, dis_fg = self._colors_for_variant()
        if self._state != "normal":
            fill = self._palette.control_bg if self._variant != "subtle" else surf_bg
            border_c = self._palette.divider if self._variant != "subtle" else ""
            text_c = dis_fg
        elif self._pressed:
            fill = press_fill
            border_c = self._palette.accent if self._focused else border
            text_c = fg
        else:
            fill = lerp_color(base_fill, hover_fill, self._hover_t)
            border_c = self._palette.accent if self._focused else border
            text_c = fg

        bw = 2.0 if (self._focused and self._state == "normal") else (1.0 if border_c else 0.0)
        self.delete("all")
        self._img_ref = render_rounded_rect(
            w, h, self._radius, fill=fill, border=border_c, bg=surf_bg, border_width=bw, master=self
        )
        self.create_image(0, 0, anchor="nw", image=self._img_ref)

        tw = _measure_text(self, self._text, self._font) if self._text else 0
        iw = _measure_text(self, self._icon, self._fonts.icon_sm) if self._icon else 0
        gap = 7 if (tw and iw) else 0
        total_w = tw + iw + gap
        start_x = (w - total_w) / 2.0
        cy = h / 2.0 + (0.5 if self._pressed else 0.0)

        if self._icon:
            self.create_text(
                start_x + iw / 2.0,
                cy,
                text=self._icon,
                font=self._fonts.icon_sm,
                fill=text_c,
                anchor="center",
            )
            start_x += iw + gap
        if self._text:
            self.create_text(
                start_x + tw / 2.0,
                cy,
                text=self._text,
                font=self._font,
                fill=text_c,
                anchor="center",
            )

    def configure(self, cnf=None, **kw):  # type: ignore[override]
        changed = False
        if "text" in kw:
            self._text = kw.pop("text")
            changed = True
        if "icon" in kw:
            self._icon = kw.pop("icon")
            changed = True
        if "variant" in kw:
            self._variant = kw.pop("variant")
            changed = True
        if "command" in kw:
            self._command = kw.pop("command")
        if "state" in kw:
            self._state = kw.pop("state")
            kw["cursor"] = "hand2" if self._state == "normal" else "arrow"
            kw["takefocus"] = 1 if self._state == "normal" else 0
            if self._state != "normal":
                self._hovered = False
                self._pressed = False
                self._hover_t = 0.0
            changed = True
        if "bg_surface" in kw:
            self._bg_surface = kw.pop("bg_surface")
            changed = True

        res = super().configure(cnf, **kw) if (cnf or kw) else None
        if changed:
            if not self._expand_x:
                try:
                    super().configure(width=self._compute_desired_width())
                except tk.TclError:
                    pass
            self._redraw()
        return res

    config = configure

    def apply_theme(self, palette: ThemePalette, bg_surface: Optional[str] = None) -> None:
        self._palette = palette
        if bg_surface is not None:
            self._bg_surface = bg_surface
        self._redraw()


class FluentToggleSwitch(tk.Canvas):
    """WinUI 3 ToggleSwitch with sliding/stretching thumb and smooth color interpolation."""

    TRACK_W = 42
    TRACK_H = 22

    def __init__(
        self,
        master: tk.Misc,
        palette: ThemePalette,
        fonts: FontSet,
        animator: AnimationEngine,
        variable: tk.BooleanVar,
        command: Optional[Callable[[], None]] = None,
        show_label: bool = True,
        on_text: str = "Bật",
        off_text: str = "Tắt",
        bg_surface: Optional[str] = None,
    ) -> None:
        self._palette = palette
        self._fonts = fonts
        self._animator = animator
        self._var = variable
        self._command = command
        self._show_label = show_label
        self._on_text = on_text
        self._off_text = off_text
        self._bg_surface = bg_surface
        self._anim_key = f"toggle_{id(self)}"
        self._hover_key = f"toggle_h_{id(self)}"

        self._pos = 1.0 if bool(variable.get()) else 0.0
        self._hover_t = 0.0
        self._pressed = False
        self._focused = False
        self._internal_set = False
        self._track_img = None
        self._thumb_img = None

        label_w = (max(_measure_text(master, on_text, fonts.body), _measure_text(master, off_text, fonts.body)) + 10) if show_label else 0
        total_w = label_w + self.TRACK_W + 4
        surf = bg_surface or _parent_bg(master, palette.card_bg)

        super().__init__(
            master,
            width=total_w,
            height=self.TRACK_H + 6,
            bg=surf,
            highlightthickness=0,
            bd=0,
            takefocus=1,
            cursor="hand2",
        )
        self._label_w = label_w

        self._trace_id = self._var.trace_add("write", self._on_var_changed)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<FocusIn>", lambda _e: self._set_focus(True))
        self.bind("<FocusOut>", lambda _e: self._set_focus(False))
        self.bind("<space>", lambda _e: self._toggle())
        self.bind("<Return>", lambda _e: self._toggle())
        self.bind("<Destroy>", self._on_destroy)

        self._redraw()

    def _on_destroy(self, _e: tk.Event) -> None:
        try:
            self._var.trace_remove("write", self._trace_id)
        except Exception:
            pass

    def _set_focus(self, val: bool) -> None:
        self._focused = val
        self._redraw()

    def _on_enter(self, _e: tk.Event) -> None:
        start = self._hover_t

        def frame(u: float) -> None:
            self._hover_t = lerp(start, 1.0, u)
            self._redraw()

        self._animator.animate(self._hover_key, 110, frame, easing=ease_out_fluent)

    def _on_leave(self, _e: tk.Event) -> None:
        self._pressed = False
        start = self._hover_t

        def frame(u: float) -> None:
            self._hover_t = lerp(start, 0.0, u)
            self._redraw()

        self._animator.animate(self._hover_key, 140, frame, easing=ease_out_fluent)

    def _on_press(self, _e: tk.Event) -> None:
        self._pressed = True
        self._redraw()

    def _on_release(self, event: tk.Event) -> None:
        was_pressed = self._pressed
        self._pressed = False
        if was_pressed and 0 <= event.x <= self.winfo_width() and 0 <= event.y <= self.winfo_height():
            self._toggle()
        else:
            self._redraw()

    def _toggle(self) -> None:
        self._internal_set = True
        new_val = not bool(self._var.get())
        self._var.set(new_val)
        self._internal_set = False
        self._animate_to(1.0 if new_val else 0.0)
        if self._command:
            self._command()

    def _on_var_changed(self, *_args) -> None:
        if self._internal_set:
            return
        try:
            target = 1.0 if bool(self._var.get()) else 0.0
        except Exception:
            return
        self._animate_to(target)

    def _animate_to(self, target: float) -> None:
        start = self._pos

        def frame(u: float) -> None:
            self._pos = lerp(start, target, u)
            self._redraw()

        self._animator.animate(self._anim_key, 180, frame, easing=ease_out_fluent)

    def _redraw(self) -> None:
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return

        p = self._palette
        surf = self._bg_surface or _parent_bg(self, p.card_bg)
        try:
            super().configure(bg=surf)
        except tk.TclError:
            return

        self.delete("all")
        t = self._pos
        tx = self._label_w + 2
        ty = 3

        if self._show_label:
            lbl = self._on_text if t >= 0.5 else self._off_text
            self.create_text(
                self._label_w - 8,
                ty + self.TRACK_H / 2.0,
                text=lbl,
                font=self._fonts.body,
                fill=p.text_secondary,
                anchor="e",
            )

        track_fill = lerp_color(p.toggle_off_bg, p.accent, t)
        track_border = lerp_color(p.toggle_off_border, p.accent, t)
        if self._focused:
            track_border = p.accent_text

        self._track_img = render_pill(
            self.TRACK_W,
            self.TRACK_H,
            fill=track_fill,
            border=track_border,
            bg=surf,
            border_width=1.0,
            master=self,
        )
        self.create_image(tx, ty, anchor="nw", image=self._track_img)

        thumb_color = lerp_color(p.toggle_off_thumb, p.text_on_accent, t)
        thumb_h = int(round(12 + 2 * self._hover_t))
        thumb_w = 16 if self._pressed else thumb_h
        min_x = tx + 5
        max_x = tx + self.TRACK_W - 5 - thumb_w
        cx = lerp(min_x, max_x, t)
        cy = ty + (self.TRACK_H - thumb_h) / 2.0

        self._thumb_img = render_pill(
            thumb_w, thumb_h, fill=thumb_color, border="", bg=track_fill, border_width=0, master=self
        )
        self.create_image(cx, cy, anchor="nw", image=self._thumb_img)

    def apply_theme(self, palette: ThemePalette, bg_surface: Optional[str] = None) -> None:
        self._palette = palette
        if bg_surface is not None:
            self._bg_surface = bg_surface
        self._redraw()


class FluentStatusBadge(tk.Canvas):
    """Semantic rounded pill badge for pipeline step statuses."""

    def __init__(
        self,
        master: tk.Misc,
        palette: ThemePalette,
        fonts: FontSet,
        status: str = "pending",
        detail: str = "Chờ",
        bg_surface: Optional[str] = None,
    ) -> None:
        self._palette = palette
        self._fonts = fonts
        self._status = status
        self._detail = detail
        self._bg_surface = bg_surface
        self._img_ref = None

        surf = bg_surface or _parent_bg(master, palette.card_bg)
        super().__init__(master, width=60, height=22, bg=surf, highlightthickness=0, bd=0)
        self._redraw()

    def _colors(self) -> Tuple[str, str]:
        p = self._palette
        mapping = {
            "pending": (p.text_tertiary, p.control_bg),
            "skipped": (p.text_tertiary, p.control_bg),
            "running": (p.warning_fg, p.warning_bg),
            "warning": (p.warning_fg, p.warning_bg),
            "done": (p.success_fg, p.success_bg),
            "error": (p.error_fg, p.error_bg),
            "info": (p.info_fg, p.info_bg),
        }
        return mapping.get(self._status, (p.text_tertiary, p.control_bg))

    def set_status(self, status: str, detail: str = "") -> None:
        defaults = {
            "pending": "Chờ",
            "running": "Đang chạy",
            "done": "Xong",
            "skipped": "Bỏ qua",
            "warning": "Cảnh báo",
            "error": "Lỗi",
        }
        self._status = status
        self._detail = detail or defaults.get(status, "Chờ")
        self._redraw()

    def _redraw(self) -> None:
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        surf = self._bg_surface or _parent_bg(self, self._palette.card_bg)
        fg, bg = self._colors()
        tw = _measure_text(self, self._detail, self._fonts.caption)
        w = max(54, tw + 18)
        h = 22
        super().configure(width=w, height=h, bg=surf)
        self.delete("all")
        self._img_ref = render_pill(w, h, fill=bg, border="", bg=surf, border_width=0, master=self)
        self.create_image(0, 0, anchor="nw", image=self._img_ref)
        self.create_text(w / 2.0, h / 2.0, text=self._detail, font=self._fonts.caption, fill=fg, anchor="center")

    def apply_theme(self, palette: ThemePalette, bg_surface: Optional[str] = None) -> None:
        self._palette = palette
        if bg_surface is not None:
            self._bg_surface = bg_surface
        self._redraw()


class FluentCard(tk.Canvas):
    """9-slice anti-aliased rounded container — zero image allocation on resize."""

    def __init__(
        self,
        master: tk.Misc,
        palette: ThemePalette,
        radius: int = 6,
        padx: int = 16,
        pady: int = 12,
        bg_outer: Optional[str] = None,
        fill_color: Optional[str] = None,
        border_color: Optional[str] = None,
        expand_body: bool = False,
        use_body: bool = True,
    ) -> None:
        self._palette = palette
        self._radius = radius
        self._padx = padx
        self._pady = pady
        self._bg_outer = bg_outer
        self._fill_color = fill_color
        self._border_color = border_color
        self._expand_body = expand_body
        self._use_body = use_body
        self._drawn_size = (0, 0)
        self._last_inner_size = (0, 0)
        self._last_canvas_h = 48
        self._corner_size = max(2, int(round(radius)) + 1)
        self._corner_imgs: Tuple = ()
        self._corner_key: Optional[Tuple] = None
        self._bg_items_created = False

        outer = bg_outer or _parent_bg(master, palette.bg_content)
        fill = fill_color or palette.card_bg

        super().__init__(master, bg=outer, highlightthickness=0, bd=0, height=48)
        self.body: Optional[tk.Frame]
        self._win_id: Optional[int]
        if use_body:
            self.body = tk.Frame(self, bg=fill)
            self._win_id = self.create_window(padx, pady, anchor="nw", window=self.body)
            self.body.bind("<Configure>", self._on_body_configure)
        else:
            self.body = None
            self._win_id = None

        self._ensure_bg_items()
        self._update_bg_colors()

        self.bind("<Configure>", self._on_configure)

    def _current_outer(self) -> str:
        return self._bg_outer or _parent_bg(self, self._palette.bg_content)

    def _current_fill(self) -> str:
        return self._fill_color or self._palette.card_bg

    def _current_border(self) -> str:
        return self._border_color if self._border_color is not None else self._palette.card_border

    def _ensure_bg_items(self) -> None:
        if self._bg_items_created:
            return
        fill = self._current_fill()
        border = self._current_border()
        self._rect_h = self.create_rectangle(0, 0, 1, 1, fill=fill, outline="", tags="card_bg")
        self._rect_v = self.create_rectangle(0, 0, 1, 1, fill=fill, outline="", tags="card_bg")
        self._line_top = self.create_line(0, 0, 1, 0, fill=border or fill, width=1, tags="card_bg")
        self._line_bot = self.create_line(0, 0, 1, 0, fill=border or fill, width=1, tags="card_bg")
        self._line_left = self.create_line(0, 0, 0, 1, fill=border or fill, width=1, tags="card_bg")
        self._line_right = self.create_line(0, 0, 0, 1, fill=border or fill, width=1, tags="card_bg")
        self._img_nw = self.create_image(0, 0, anchor="nw", tags="card_bg")
        self._img_ne = self.create_image(0, 0, anchor="nw", tags="card_bg")
        self._img_sw = self.create_image(0, 0, anchor="nw", tags="card_bg")
        self._img_se = self.create_image(0, 0, anchor="nw", tags="card_bg")
        self.tag_lower("card_bg")
        self._bg_items_created = True

    def _update_bg_colors(self) -> None:
        try:
            if not self.winfo_exists():
                return
            self._ensure_bg_items()
            outer = self._current_outer()
            fill = self._current_fill()
            border = self._current_border()
            super().configure(bg=outer)
            if self.body is not None:
                self.body.configure(bg=fill)

            key = (self._radius, fill, border, outer)
            if key != self._corner_key:
                c, nw, ne, sw, se = render_rounded_corners(
                    self._radius,
                    fill=fill,
                    border=border,
                    bg=outer,
                    border_width=1.0 if border else 0.0,
                    master=self,
                )
                self._corner_size = c
                self._corner_imgs = (nw, ne, sw, se)
                self._corner_key = key
                self.itemconfigure(self._img_nw, image=nw)
                self.itemconfigure(self._img_ne, image=ne)
                self.itemconfigure(self._img_sw, image=sw)
                self.itemconfigure(self._img_se, image=se)

            self.itemconfigure(self._rect_h, fill=fill)
            self.itemconfigure(self._rect_v, fill=fill)
            line_state = "normal" if border else "hidden"
            line_color = border if border else fill
            for lid in (self._line_top, self._line_bot, self._line_left, self._line_right):
                self.itemconfigure(lid, fill=line_color, state=line_state)

            w, h = self.winfo_width(), self.winfo_height()
            if w > 4 and h > 4:
                self._update_bg_geometry(w, h)
        except tk.TclError:
            pass

    def _update_bg_geometry(self, w: int, h: int) -> None:
        if not self._bg_items_created or w <= 2 or h <= 2:
            return
        self._drawn_size = (w, h)
        c = self._corner_size
        border = self._current_border()
        bw = 1 if border else 0

        if w < 2 * c or h < 2 * c:
            self.coords(self._rect_h, bw, bw, max(bw, w - bw), max(bw, h - bw))
            self.coords(self._rect_v, bw, bw, max(bw, w - bw), max(bw, h - bw))
            for iid in (self._img_nw, self._img_ne, self._img_sw, self._img_se):
                self.itemconfigure(iid, state="hidden")
            if border:
                self.coords(self._line_top, 0, 0, w - 1, 0)
                self.coords(self._line_bot, 0, h - 1, w - 1, h - 1)
                self.coords(self._line_left, 0, 0, 0, h - 1)
                self.coords(self._line_right, w - 1, 0, w - 1, h - 1)
            return

        # Inner cross fill (avoids overwriting 1px outer borders or corner arcs)
        self.coords(self._rect_h, bw, c, max(bw, w - bw), max(c, h - c))
        self.coords(self._rect_v, c, bw, max(c, w - c), max(bw, h - bw))

        # 4 straight 1px borders connecting the corners
        if border:
            self.coords(self._line_top, c, 0, max(c, w - c), 0)
            self.coords(self._line_bot, c, h - 1, max(c, w - c), h - 1)
            self.coords(self._line_left, 0, c, 0, max(c, h - c))
            self.coords(self._line_right, w - 1, c, w - 1, max(c, h - c))

        # 4 anti-aliased corner images
        self.itemconfigure(self._img_nw, state="normal")
        self.itemconfigure(self._img_ne, state="normal")
        self.itemconfigure(self._img_sw, state="normal")
        self.itemconfigure(self._img_se, state="normal")
        self.coords(self._img_nw, 0, 0)
        self.coords(self._img_ne, w - c, 0)
        self.coords(self._img_sw, 0, h - c)
        self.coords(self._img_se, w - c, h - c)

    def _on_configure(self, event: tk.Event) -> None:
        w, h = event.width, event.height
        if w <= 4 or h <= 4:
            return
        if self._win_id is not None:
            inner_w = max(10, w - self._padx * 2)
            if self._expand_body:
                inner_h = max(10, h - self._pady * 2)
                new_inner = (inner_w, inner_h)
                if new_inner != self._last_inner_size:
                    self._last_inner_size = new_inner
                    self.itemconfigure(self._win_id, width=inner_w, height=inner_h)
            else:
                new_inner = (inner_w, 0)
                if new_inner != self._last_inner_size:
                    self._last_inner_size = new_inner
                    self.itemconfigure(self._win_id, width=inner_w)

        if (w, h) != self._drawn_size:
            self._update_bg_geometry(w, h)

    def _on_body_configure(self, _e: tk.Event) -> None:
        if self._expand_body or self.body is None:
            return
        try:
            req_h = self.body.winfo_reqheight() + self._pady * 2
            if req_h != self._last_canvas_h and req_h > 4:
                self._last_canvas_h = req_h
                super().configure(height=req_h)
                w = self.winfo_width()
                if w > 4:
                    self._update_bg_geometry(w, req_h)
        except tk.TclError:
            pass

    def _redraw_bg(self) -> None:
        self._update_bg_colors()

    def set_fill(self, fill: str, border: Optional[str] = None) -> None:
        self._fill_color = fill
        if border is not None:
            self._border_color = border
        self._update_bg_colors()

    def apply_theme(self, palette: ThemePalette, bg_outer: Optional[str] = None) -> None:
        self._palette = palette
        if bg_outer is not None:
            self._bg_outer = bg_outer
        self._fill_color = None
        self._border_color = None
        self._corner_key = None
        self._update_bg_colors()


class FluentSettingsCard(FluentCard):
    """WinUI 3 SettingsCard drawn directly on 9-slice Canvas for ultra-fast resizing."""

    def __init__(
        self,
        master: tk.Misc,
        palette: ThemePalette,
        fonts: FontSet,
        title: str,
        description: str = "",
        icon: str = "",
        on_click: Optional[Callable[[], None]] = None,
        animator: Optional[AnimationEngine] = None,
        bg_outer: Optional[str] = None,
        pady: int = 12,
    ) -> None:
        super().__init__(master, palette, radius=6, padx=16, pady=pady, bg_outer=bg_outer, use_body=False)
        self._fonts = fonts
        self._title_str = title
        self._desc_str = description
        self._icon_str = icon
        self._on_click = on_click
        self._animator = animator
        self._hover_t = 0.0
        self._anim_key = f"scard_{id(self)}"
        self._last_layout_key: Optional[Tuple] = None

        self._icon_item: Optional[int] = None
        if icon:
            self._icon_item = self.create_text(
                28, 30, text=icon, font=fonts.icon_lg, fill=palette.text_primary, anchor="center"
            )

        text_x = 52 if icon else 16
        self._title_item = self.create_text(
            text_x, pady, text=title, font=fonts.body_strong, fill=palette.text_primary, anchor="nw"
        )

        self._desc_item: Optional[int] = None
        if description:
            self._desc_item = self.create_text(
                text_x,
                pady + 18,
                text=description,
                font=fonts.caption,
                fill=palette.text_secondary,
                anchor="nw",
                width=460,
            )

        self._chev_item: Optional[int] = None
        if on_click is not None:
            self._chev_item = self.create_text(
                200, 30, text=ICONS["chevron_right"], font=fonts.icon_sm, fill=palette.text_secondary, anchor="center"
            )

        self.control_frame = tk.Frame(self, bg=palette.card_bg)
        self.control_frame.place(relx=1.0, rely=0.5, anchor="e", x=(-36 if on_click is not None else -16))
        self.control_frame.bind("<Configure>", lambda _e: self._layout_text(), add="+")

        self._layout_text(force=True)

        if on_click is not None:
            self.configure(cursor="hand2")
            self.control_frame.configure(cursor="hand2")
            for w in (self, self.control_frame):
                w.bind("<Enter>", self._on_enter, add="+")
                w.bind("<Leave>", self._on_leave, add="+")
                w.bind("<ButtonRelease-1>", self._handle_click, add="+")

    def _on_configure(self, event: tk.Event) -> None:
        w, h = event.width, event.height
        if w <= 4 or h <= 4:
            return
        self._layout_text(w_override=w)
        if (w, h) != self._drawn_size:
            self._update_bg_geometry(w, h)

    def _layout_text(self, w_override: Optional[int] = None, force: bool = False) -> None:
        try:
            if not self.winfo_exists():
                return
            w = w_override if w_override is not None else self.winfo_width()
            ctrl_w = self.control_frame.winfo_reqwidth() if self.control_frame.winfo_children() else 0
            ctrl_h = self.control_frame.winfo_reqheight() if self.control_frame.winfo_children() else 0
        except tk.TclError:
            return

        effective_w = w if w > 20 else 680
        right_pad = (ctrl_w + (46 if self._on_click is not None else 28)) if ctrl_w > 0 else (42 if self._on_click is not None else 18)
        text_x = 52 if self._icon_str else 16
        avail_w = max(120, effective_w - text_x - right_pad)

        layout_key = (effective_w, ctrl_w, ctrl_h, self._title_str, self._desc_str)
        if not force and layout_key == self._last_layout_key:
            return
        self._last_layout_key = layout_key

        if self._desc_item is not None:
            self.itemconfigure(self._desc_item, width=avail_w)

        tb = self.bbox(self._title_item)
        title_h = (tb[3] - tb[1]) if tb else 18
        desc_h = 0
        if self._desc_item is not None and self._desc_str:
            db = self.bbox(self._desc_item)
            desc_h = (db[3] - db[1]) if db else 14

        text_h = title_h + ((2 + desc_h) if desc_h else 0)
        min_h = 60 if self._desc_str else 48
        target_h = max(min_h, text_h + self._pady * 2, ctrl_h + 18)

        start_y = max(6.0, (target_h - text_h) / 2.0)
        self.coords(self._title_item, text_x, start_y)
        if self._desc_item is not None:
            self.coords(self._desc_item, text_x, start_y + title_h + 2)
        if self._icon_item is not None:
            self.coords(self._icon_item, 28, target_h / 2.0)
        if self._chev_item is not None and w > 20:
            self.coords(self._chev_item, w - 18, target_h / 2.0)

        if target_h != self._last_canvas_h:
            self._last_canvas_h = target_h
            super(FluentCard, self).configure(height=target_h)
            if w > 4:
                self._update_bg_geometry(w, target_h)

    def set_text(self, title: Optional[str] = None, description: Optional[str] = None) -> None:
        changed = False
        if title is not None and title != self._title_str:
            self._title_str = title
            self.itemconfigure(self._title_item, text=title)
            changed = True
        if description is not None and description != self._desc_str:
            self._desc_str = description
            if self._desc_item is None:
                text_x = 52 if self._icon_str else 16
                self._desc_item = self.create_text(
                    text_x,
                    self._pady + 18,
                    text=description,
                    font=self._fonts.caption,
                    fill=self._palette.text_secondary,
                    anchor="nw",
                    width=460,
                )
            else:
                self.itemconfigure(self._desc_item, text=description)
            changed = True
        if changed:
            self._layout_text(force=True)

    def _paint_bg(self, bg: str) -> None:
        self._fill_color = bg
        self._update_bg_colors()
        try:
            self.control_frame.configure(bg=bg)
        except tk.TclError:
            pass

    def _on_enter(self, _e: tk.Event) -> None:
        if not self._on_click:
            return
        if self._animator is None:
            self._paint_bg(self._palette.card_hover)
            return
        start = self._hover_t

        def frame(u: float) -> None:
            self._hover_t = lerp(start, 1.0, u)
            self._paint_bg(lerp_color(self._palette.card_bg, self._palette.card_hover, self._hover_t))

        self._animator.animate(self._anim_key, 110, frame, easing=ease_out_fluent)

    def _on_leave(self, _e: tk.Event) -> None:
        if not self._on_click:
            return
        if self._animator is None:
            self._paint_bg(self._palette.card_bg)
            return
        start = self._hover_t

        def frame(u: float) -> None:
            self._hover_t = lerp(start, 0.0, u)
            self._paint_bg(lerp_color(self._palette.card_bg, self._palette.card_hover, self._hover_t))

        self._animator.animate(self._anim_key, 140, frame, easing=ease_out_fluent)

    def _handle_click(self, _e: tk.Event) -> None:
        if self._on_click:
            self._on_click()

    def apply_theme(self, palette: ThemePalette, bg_outer: Optional[str] = None) -> None:
        super().apply_theme(palette, bg_outer=bg_outer)
        self.control_frame.configure(bg=palette.card_bg)
        self.itemconfigure(self._title_item, fill=palette.text_primary)
        if self._icon_item is not None:
            self.itemconfigure(self._icon_item, fill=palette.text_primary)
        if self._desc_item is not None:
            self.itemconfigure(self._desc_item, fill=palette.text_secondary)
        if self._chev_item is not None:
            self.itemconfigure(self._chev_item, fill=palette.text_secondary)


class FluentExpander(FluentCard):
    """WinUI 3 SettingsExpander with smooth animated expand/collapse height."""

    def __init__(
        self,
        master: tk.Misc,
        palette: ThemePalette,
        fonts: FontSet,
        animator: AnimationEngine,
        title: str,
        description: str = "",
        icon: str = "",
        expanded: bool = False,
        bg_outer: Optional[str] = None,
    ) -> None:
        super().__init__(master, palette, radius=6, padx=2, pady=2, bg_outer=bg_outer)
        self._fonts = fonts
        self._animator = animator
        self._expanded = bool(expanded)
        self._anim_key = f"exp_{id(self)}"
        self._cur_content_h = 0

        self._header = tk.Frame(self.body, bg=palette.card_bg, padx=14, pady=12, cursor="hand2")
        self._header.pack(fill="x")
        self._header.columnconfigure(1, weight=1)

        self._icon_lbl: Optional[tk.Label] = None
        if icon:
            self._icon_lbl = tk.Label(
                self._header,
                text=icon,
                font=fonts.icon_lg,
                fg=palette.text_primary,
                bg=palette.card_bg,
                width=2,
                cursor="hand2",
            )
            self._icon_lbl.grid(row=0, column=0, sticky="w", padx=(0, 12))

        self._title_box = tk.Frame(self._header, bg=palette.card_bg, cursor="hand2")
        self._title_box.grid(row=0, column=1, sticky="ew")

        self._title_lbl = tk.Label(
            self._title_box,
            text=title,
            font=fonts.body_strong,
            fg=palette.text_primary,
            bg=palette.card_bg,
            anchor="w",
            cursor="hand2",
        )
        self._title_lbl.pack(fill="x")

        self._desc_lbl: Optional[tk.Label] = None
        if description:
            self._desc_lbl = tk.Label(
                self._title_box,
                text=description,
                font=fonts.caption,
                fg=palette.text_secondary,
                bg=palette.card_bg,
                anchor="w",
                cursor="hand2",
            )
            self._desc_lbl.pack(fill="x", pady=(1, 0))

        self.header_controls = tk.Frame(self._header, bg=palette.card_bg)
        self.header_controls.grid(row=0, column=2, sticky="e", padx=(8, 8))

        self._chevron = tk.Label(
            self._header,
            text=ICONS["chevron_up"] if self._expanded else ICONS["chevron_down"],
            font=fonts.icon_sm,
            fg=palette.text_secondary,
            bg=palette.card_bg,
            cursor="hand2",
        )
        self._chevron.grid(row=0, column=3, sticky="e")

        self._divider = tk.Frame(self.body, bg=palette.divider, height=1)
        self._clip = tk.Frame(self.body, bg=palette.card_bg_secondary, height=0)
        self._clip.pack_propagate(False)
        self.content = tk.Frame(self._clip, bg=palette.card_bg_secondary, padx=16, pady=12)
        self.content.pack(fill="x", anchor="n")

        if self._expanded:
            self._divider.pack(fill="x")
            self._clip.pack(fill="x")
            self.after(20, self._sync_expanded_height)

        for w in self._header_clickable():
            w.bind("<ButtonRelease-1>", lambda _e: self.toggle(), add="+")
            w.bind("<Enter>", lambda _e: self._set_header_bg(self._palette.card_hover), add="+")
            w.bind("<Leave>", lambda _e: self._set_header_bg(self._palette.card_bg), add="+")

    def _header_clickable(self) -> List[tk.Widget]:
        items: List[tk.Widget] = [self._header, self._title_box, self._title_lbl, self._chevron]
        if self._icon_lbl:
            items.append(self._icon_lbl)
        if self._desc_lbl:
            items.append(self._desc_lbl)
        return items

    def _set_header_bg(self, bg: str) -> None:
        try:
            self._header.configure(bg=bg)
            self._title_box.configure(bg=bg)
            self._title_lbl.configure(bg=bg)
            self.header_controls.configure(bg=bg)
            self._chevron.configure(bg=bg)
            if self._icon_lbl:
                self._icon_lbl.configure(bg=bg)
            if self._desc_lbl:
                self._desc_lbl.configure(bg=bg)
        except tk.TclError:
            pass

    def _target_height(self) -> int:
        try:
            self.content.update_idletasks()
            return max(1, self.content.winfo_reqheight())
        except tk.TclError:
            return 1

    def _sync_expanded_height(self) -> None:
        if not self._expanded:
            return
        try:
            th = self._target_height()
            self._cur_content_h = th
            self._clip.configure(height=th)
        except tk.TclError:
            pass

    @property
    def is_expanded(self) -> bool:
        return self._expanded

    def toggle(self) -> None:
        self.set_expanded(not self._expanded)

    def set_expanded(self, expanded: bool, animate: bool = True) -> None:
        target_state = bool(expanded)
        if target_state == self._expanded and animate:
            return
        self._expanded = target_state
        self._chevron.configure(text=ICONS["chevron_up"] if self._expanded else ICONS["chevron_down"])

        if self._expanded:
            if not self._divider.winfo_manager():
                self._divider.pack(fill="x")
            if not self._clip.winfo_manager():
                self._clip.pack(fill="x")
            start_h = self._cur_content_h
            end_h = self._target_height()

            def frame(u: float) -> None:
                h = max(0, int(round(lerp(start_h, end_h, u))))
                self._cur_content_h = h
                self._clip.configure(height=h)

            if animate:
                self._animator.animate(self._anim_key, 200, frame, easing=ease_out_fluent)
            else:
                self._animator.cancel(self._anim_key)
                frame(1.0)
        else:
            start_h = self._cur_content_h or self._target_height()

            def frame(u: float) -> None:
                h = max(0, int(round(lerp(start_h, 0, u))))
                self._cur_content_h = h
                self._clip.configure(height=h)

            def done() -> None:
                if not self._expanded:
                    self._clip.pack_forget()
                    self._divider.pack_forget()

            if animate:
                self._animator.animate(self._anim_key, 190, frame, easing=ease_out_fluent, on_complete=done)
            else:
                self._animator.cancel(self._anim_key)
                frame(1.0)
                done()

    def apply_theme(self, palette: ThemePalette, bg_outer: Optional[str] = None) -> None:
        super().apply_theme(palette, bg_outer=bg_outer)
        self._set_header_bg(palette.card_bg)
        self._title_lbl.configure(fg=palette.text_primary)
        self._chevron.configure(fg=palette.text_secondary)
        if self._icon_lbl:
            self._icon_lbl.configure(fg=palette.text_primary)
        if self._desc_lbl:
            self._desc_lbl.configure(fg=palette.text_secondary)
        self._divider.configure(bg=palette.divider)
        self._clip.configure(bg=palette.card_bg_secondary)
        self.content.configure(bg=palette.card_bg_secondary)


class FluentInfoBar(FluentCard):
    """WinUI 3 InfoBar with semantic severity tint, icon, title, message, and action slot."""

    def __init__(
        self,
        master: tk.Misc,
        palette: ThemePalette,
        fonts: FontSet,
        severity: str = "info",
        title: str = "",
        message: str = "",
        bg_outer: Optional[str] = None,
    ) -> None:
        self._severity = severity
        self._fonts = fonts
        fg, bg = self._severity_colors(palette, severity)
        super().__init__(
            master, palette, radius=6, padx=14, pady=10, bg_outer=bg_outer, fill_color=bg, border_color=palette.card_border
        )

        self.body.columnconfigure(1, weight=1)
        self._icon_lbl = tk.Label(
            self.body, text=self._severity_icon(severity), font=fonts.icon_md, fg=fg, bg=bg, width=2
        )
        self._icon_lbl.grid(row=0, column=0, sticky="nw", padx=(0, 8), pady=(1, 0))

        self._msg_frame = tk.Frame(self.body, bg=bg)
        self._msg_frame.grid(row=0, column=1, sticky="ew")

        self._title_lbl = tk.Label(
            self._msg_frame, text=title, font=fonts.body_strong, fg=palette.text_primary, bg=bg, anchor="w", justify="left"
        )
        if title:
            self._title_lbl.pack(side="left", padx=(0, 8))

        self._msg_lbl = tk.Label(
            self._msg_frame,
            text=message,
            font=fonts.body,
            fg=palette.text_secondary,
            bg=bg,
            anchor="w",
            justify="left",
            wraplength=540,
        )
        self._msg_lbl.pack(side="left", fill="x", expand=True)

        self.action_frame = tk.Frame(self.body, bg=bg)
        self.action_frame.grid(row=0, column=2, sticky="e", padx=(10, 0))

    @staticmethod
    def _severity_colors(palette: ThemePalette, severity: str) -> Tuple[str, str]:
        if severity == "success":
            return palette.success_fg, palette.success_bg
        if severity == "warning":
            return palette.warning_fg, palette.warning_bg
        if severity == "error":
            return palette.error_fg, palette.error_bg
        return palette.info_fg, palette.info_bg

    @staticmethod
    def _severity_icon(severity: str) -> str:
        if severity == "success":
            return ICONS["check"]
        if severity == "warning":
            return ICONS["warning"]
        if severity == "error":
            return ICONS["error"]
        return ICONS["info"]

    def set_content(self, severity: str, title: str = "", message: str = "") -> None:
        self._severity = severity
        fg, bg = self._severity_colors(self._palette, severity)
        self._fill_color = bg
        self._redraw_bg()
        self.body.configure(bg=bg)
        self._msg_frame.configure(bg=bg)
        self.action_frame.configure(bg=bg)
        self._icon_lbl.configure(text=self._severity_icon(severity), fg=fg, bg=bg)
        if title:
            self._title_lbl.configure(text=title, fg=self._palette.text_primary, bg=bg)
            if not self._title_lbl.winfo_manager():
                self._title_lbl.pack(side="left", padx=(0, 8), before=self._msg_lbl)
        else:
            self._title_lbl.pack_forget()
        self._msg_lbl.configure(text=message, fg=self._palette.text_secondary, bg=bg)

    def apply_theme(self, palette: ThemePalette, bg_outer: Optional[str] = None) -> None:
        self._palette = palette
        if bg_outer is not None:
            self._bg_outer = bg_outer
        self._border_color = palette.card_border
        self.set_content(self._severity, self._title_lbl.cget("text"), self._msg_lbl.cget("text"))


class FluentProgressBar(tk.Canvas):
    """Thin 4px WinUI 3 ProgressBar supporting determinate and indeterminate shimmer modes."""

    def __init__(
        self,
        master: tk.Misc,
        palette: ThemePalette,
        animator: AnimationEngine,
        height: int = 4,
        bg_surface: Optional[str] = None,
    ) -> None:
        self._palette = palette
        self._animator = animator
        self._height = height
        self._bg_surface = bg_surface
        self._anim_key = f"prog_{id(self)}"
        self._indeterminate = False
        self._phase = 0.0
        self._ratio = 0.0
        self._last_w = 0

        surf = bg_surface or _parent_bg(master, palette.card_bg)
        super().__init__(master, height=height, bg=surf, highlightthickness=0, bd=0)
        self.bind("<Configure>", self._on_configure)

    def _on_configure(self, event: tk.Event) -> None:
        if event.width != self._last_w and event.width > 4:
            self._last_w = event.width
            self._redraw()

    def start_indeterminate(self) -> None:
        self._indeterminate = True

        def frame(t: float) -> None:
            self._phase = t
            self._redraw()

        self._animator.animate_loop(self._anim_key, 1150, frame)

    def stop(self) -> None:
        self._indeterminate = False
        self._animator.cancel(self._anim_key)
        self._ratio = 0.0
        self._redraw()

    def set_progress(self, ratio: float) -> None:
        self._indeterminate = False
        self._animator.cancel(self._anim_key)
        self._ratio = max(0.0, min(1.0, float(ratio)))
        self._redraw()

    def _redraw(self) -> None:
        try:
            if not self.winfo_exists():
                return
            w = self.winfo_width()
            h = self.winfo_height() or self._height
            if w <= 4:
                return
            surf = self._bg_surface or _parent_bg(self, self._palette.card_bg)
            super().configure(bg=surf)
            self.delete("all")
            self.create_rectangle(0, 0, w, h, fill=self._palette.divider, outline="")
            if self._indeterminate:
                seg_w = max(48, w * 0.30)
                start_x = -seg_w + (w + seg_w) * self._phase
                x0 = max(0, start_x)
                x1 = min(w, start_x + seg_w)
                if x1 > x0:
                    self.create_rectangle(x0, 0, x1, h, fill=self._palette.accent, outline="")
            elif self._ratio > 0.0:
                self.create_rectangle(0, 0, int(round(w * self._ratio)), h, fill=self._palette.accent, outline="")
        except tk.TclError:
            pass

    def apply_theme(self, palette: ThemePalette, bg_surface: Optional[str] = None) -> None:
        self._palette = palette
        if bg_surface is not None:
            self._bg_surface = bg_surface
        self._redraw()


class FluentScrollFrame(tk.Frame):
    """Smooth inertia scrollable page frame using native Frame+place() clipping."""

    def __init__(
        self,
        master: tk.Misc,
        palette: ThemePalette,
        animator: AnimationEngine,
        padx: int = 28,
        pady: int = 20,
    ) -> None:
        self._palette = palette
        self._animator = animator
        self._anim_key = f"scroll_{id(self)}"
        self._scroll_px = 0.0
        self._last_applied_y = 0
        self._scroll_target_px = 0.0
        self._thumb_hover = False
        self._dragging = False
        self._drag_offset = 0.0
        self._last_sb_state: Optional[Tuple] = None

        super().__init__(master, bg=palette.bg_content)

        self._viewport = tk.Frame(self, bg=palette.bg_content)
        self._scrollbar = tk.Canvas(self, width=8, bg=palette.scrollbar_track, highlightthickness=0, bd=0)
        self._thumb_id = self._scrollbar.create_rectangle(2, 0, 6, 0, fill=palette.scrollbar_thumb, outline="", state="hidden")
        self._scrollbar.pack(side="right", fill="y", padx=(0, 3), pady=6)
        self._viewport.pack(side="left", fill="both", expand=True)

        self.inner = tk.Frame(self._viewport, bg=palette.bg_content, padx=padx, pady=pady)
        self.inner.place(x=0, y=0, relwidth=1.0)

        self._viewport.bind("<Configure>", self._on_viewport_or_inner_configure)
        self.inner.bind("<Configure>", self._on_viewport_or_inner_configure)

        self._scrollbar.bind("<Enter>", self._on_sb_enter)
        self._scrollbar.bind("<Leave>", self._on_sb_leave)
        self._scrollbar.bind("<ButtonPress-1>", self._on_sb_press)
        self._scrollbar.bind("<B1-Motion>", self._on_sb_drag)
        self._scrollbar.bind("<ButtonRelease-1>", lambda _e: self._stop_drag())

        self._bind_wheel_recursive(self)

    def bind_new_children(self) -> None:
        self._bind_wheel_recursive(self.inner)

    def _bind_wheel_recursive(self, widget: tk.Widget) -> None:
        widget.bind("<MouseWheel>", self._on_mousewheel, add="+")
        for child in widget.winfo_children():
            if isinstance(child, tk.Text):
                continue
            self._bind_wheel_recursive(child)

    def _max_scroll_px(self) -> float:
        try:
            total = self.inner.winfo_reqheight()
            view = self._viewport.winfo_height()
            if total <= 0 or view <= 0:
                return 0.0
            return max(0.0, float(total - view))
        except tk.TclError:
            return 0.0

    def _apply_scroll_px(self, px: float) -> None:
        max_px = self._max_scroll_px()
        clamped = max(0.0, min(max_px, px))
        self._scroll_px = clamped
        new_y = -int(round(clamped))
        if new_y != self._last_applied_y:
            self._last_applied_y = new_y
            try:
                self.inner.place_configure(y=new_y)
            except tk.TclError:
                pass
        self._update_scrollbar()

    def _on_viewport_or_inner_configure(self, _e: tk.Event) -> None:
        max_px = self._max_scroll_px()
        if self._scroll_px > max_px:
            self._apply_scroll_px(max_px)
        else:
            self._update_scrollbar()

    def handle_mousewheel(self, event: tk.Event) -> str:
        return self._on_mousewheel(event)

    def _on_mousewheel(self, event: tk.Event) -> str:
        max_px = self._max_scroll_px()
        if max_px <= 0.0:
            return "break"
        delta_px = -(event.delta / 120.0) * 108.0
        if not self._animator.is_running(self._anim_key):
            self._scroll_target_px = self._scroll_px
        self._scroll_target_px = max(0.0, min(max_px, self._scroll_target_px + delta_px))

        if not self._animator.enabled:
            self._apply_scroll_px(self._scroll_target_px)
            return "break"

        def step(dt: float) -> bool:
            max_now = self._max_scroll_px()
            self._scroll_target_px = max(0.0, min(max_now, self._scroll_target_px))
            diff = self._scroll_target_px - self._scroll_px
            if abs(diff) < 0.5 or dt >= 1.0:
                self._apply_scroll_px(self._scroll_target_px)
                return False
            factor = 1.0 - math.exp(-dt * 18.0)
            self._apply_scroll_px(self._scroll_px + diff * factor)
            return True

        if not self._animator.is_running(self._anim_key):
            self._animator.animate_continuous(self._anim_key, step)
        return "break"

    def scroll_to_top(self) -> None:
        self._animator.cancel(self._anim_key)
        self._scroll_target_px = 0.0
        self._apply_scroll_px(0.0)

    def _yview_fractions(self) -> Tuple[float, float]:
        total = self.inner.winfo_reqheight()
        view = self._viewport.winfo_height()
        if total <= 0 or view <= 0 or view >= total:
            return (0.0, 1.0)
        first = max(0.0, min(1.0, self._scroll_px / total))
        last = max(first, min(1.0, (self._scroll_px + view) / total))
        return (first, last)

    def _update_scrollbar(self) -> None:
        try:
            sb_h = self._scrollbar.winfo_height()
            if sb_h <= 10:
                return
            first, last = self._yview_fractions()
            if last - first >= 0.995:
                state_key = ("hidden",)
                if state_key != self._last_sb_state:
                    self._last_sb_state = state_key
                    self._scrollbar.itemconfigure(self._thumb_id, state="hidden")
                return
            y0 = int(round(first * sb_h))
            y1 = int(round(max(y0 + 28, last * sb_h)))
            if y1 > sb_h:
                y0 = max(0, sb_h - 28)
                y1 = sb_h
            color = self._palette.scrollbar_thumb_hover if (self._thumb_hover or self._dragging) else self._palette.scrollbar_thumb
            x0, x1 = (1, 7) if (self._thumb_hover or self._dragging) else (2, 6)
            state_key = ("normal", x0, y0, x1, y1, color)
            if state_key == self._last_sb_state:
                return
            self._last_sb_state = state_key
            self._scrollbar.coords(self._thumb_id, x0, y0, x1, y1)
            self._scrollbar.itemconfigure(self._thumb_id, fill=color, state="normal")
        except tk.TclError:
            pass

    def _on_sb_enter(self, _e: tk.Event) -> None:
        self._thumb_hover = True
        self._update_scrollbar()

    def _on_sb_leave(self, _e: tk.Event) -> None:
        self._thumb_hover = False
        self._update_scrollbar()

    def _on_sb_press(self, event: tk.Event) -> None:
        self._dragging = True
        self._animator.cancel(self._anim_key)
        sb_h = max(1, self._scrollbar.winfo_height())
        first, last = self._yview_fractions()
        thumb_y0 = first * sb_h
        thumb_h = max(28, (last - first) * sb_h)
        if thumb_y0 <= event.y <= thumb_y0 + thumb_h:
            self._drag_offset = event.y - thumb_y0
        else:
            self._drag_offset = thumb_h / 2.0
            self._on_sb_drag(event)
        self._update_scrollbar()

    def _on_sb_drag(self, event: tk.Event) -> None:
        if not self._dragging:
            return
        sb_h = max(1, self._scrollbar.winfo_height())
        total = self.inner.winfo_reqheight()
        if total <= 0:
            return
        first, last = self._yview_fractions()
        span = max(0.01, last - first)
        target_first = max(0.0, min(1.0 - span, (event.y - self._drag_offset) / sb_h))
        self._scroll_target_px = target_first * total
        self._apply_scroll_px(self._scroll_target_px)

    def _stop_drag(self) -> None:
        self._dragging = False
        self._update_scrollbar()

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.configure(bg=palette.bg_content)
        self._viewport.configure(bg=palette.bg_content)
        self._scrollbar.configure(bg=palette.scrollbar_track)
        self.inner.configure(bg=palette.bg_content)
        self._update_scrollbar()


@dataclass
class NavItemSpec:
    key: str
    label: str
    icon: str
    footer: bool = False


class FluentNavPane(tk.Frame):
    """WinUI 3 NavigationView pane with collapsible rail and sliding Accent pill indicator."""

    EXPANDED_W = 248
    COMPACT_W = 56
    ITEM_H = 38

    def __init__(
        self,
        master: tk.Misc,
        palette: ThemePalette,
        fonts: FontSet,
        animator: AnimationEngine,
        items: List[NavItemSpec],
        on_select: Callable[[str], None],
        on_quick_theme_toggle: Callable[[], None],
        initial_key: str = "home",
        on_manual_toggle: Optional[Callable[[bool], None]] = None,
        on_layout_sync: Optional[Callable[[int], None]] = None,
    ) -> None:
        super().__init__(master, bg=palette.bg_mica, width=self.EXPANDED_W)
        self.pack_propagate(False)
        self._palette = palette
        self._fonts = fonts
        self._animator = animator
        self._items = items
        self._on_select = on_select
        self._on_quick_theme_toggle = on_quick_theme_toggle
        self._on_manual_toggle = on_manual_toggle
        self._on_layout_sync = on_layout_sync

        self._expanded = True
        self._cur_width = float(self.EXPANDED_W)
        self._selected_key = initial_key
        self._hovered_key: Optional[str] = None
        self._pill_y = 0.0
        self._pill_h = 16.0
        self._item_rows: Dict[str, Tuple[tk.Frame, tk.Label, tk.Label]] = {}
        self._pill_canvas: Optional[tk.Canvas] = None
        self._nav_canvas: Optional[tk.Frame] = None

        self._build()

    def _build(self) -> None:
        p = self._palette

        # Top Hamburger + Brand
        top = tk.Frame(self, bg=p.bg_mica, height=50)
        top.pack(fill="x", pady=(8, 4))
        top.pack_propagate(False)

        self._hamburger = tk.Label(
            top,
            text=ICONS["menu"],
            font=self._fonts.icon_md,
            fg=p.text_primary,
            bg=p.bg_mica,
            width=4,
            cursor="hand2",
        )
        self._hamburger.place(x=8, y=6, width=40, height=38)
        self._hamburger.bind("<ButtonRelease-1>", lambda _e: self.toggle_compact())
        self._hamburger.bind("<Enter>", lambda _e: self._hamburger.configure(bg=self._palette.nav_hover))
        self._hamburger.bind("<Leave>", lambda _e: self._hamburger.configure(bg=self._palette.bg_mica))

        self._brand_frame = tk.Frame(top, bg=p.bg_mica)
        self._brand_frame.place(x=54, y=6)
        self._brand_icon_img = None
        self._brand_icon_lbl: Optional[tk.Label] = None
        icon_path = get_asset_path("app_icon_24.png")
        if icon_path.exists():
            try:
                self._brand_icon_img = tk.PhotoImage(file=str(icon_path), master=self)
                self._brand_icon_lbl = tk.Label(
                    self._brand_frame,
                    image=self._brand_icon_img,
                    bg=p.bg_mica,
                    bd=0,
                    highlightthickness=0,
                )
                self._brand_icon_lbl.pack(side="left", padx=(0, 8), pady=4)
            except Exception:
                self._brand_icon_img = None
                self._brand_icon_lbl = None

        self._brand_text_frame = tk.Frame(self._brand_frame, bg=p.bg_mica)
        self._brand_text_frame.pack(side="left")
        self._brand_title = tk.Label(
            self._brand_text_frame, text="True Stretched", font=self._fonts.body_strong, fg=p.text_primary, bg=p.bg_mica, anchor="w"
        )
        self._brand_title.pack(anchor="w")
        self._brand_sub = tk.Label(
            self._brand_text_frame, text="NVIDIA Display Utility", font=self._fonts.caption, fg=p.text_tertiary, bg=p.bg_mica, anchor="w"
        )
        self._brand_sub.pack(anchor="w")

        # Main nav items container with left Accent indicator overlay
        self._main_wrap = tk.Frame(self, bg=p.bg_mica)
        self._main_wrap.pack(fill="both", expand=True, pady=(4, 0))

        self._main_list = tk.Frame(self._main_wrap, bg=p.bg_mica)
        self._main_list.pack(fill="x", padx=6)

        for spec in self._items:
            if not spec.footer:
                self._add_item_row(self._main_list, spec)

        # Footer divider + quick theme toggle + footer nav items
        self._footer_div = tk.Frame(self, bg=p.divider, height=1)
        self._footer_div.pack(fill="x", padx=12, pady=(6, 6))

        self._footer_list = tk.Frame(self, bg=p.bg_mica)
        self._footer_list.pack(fill="x", padx=6, pady=(0, 10))

        # Quick Light/Dark toggle button (non-selectable action row)
        self._theme_row = tk.Frame(self._footer_list, bg=p.bg_mica, height=self.ITEM_H, cursor="hand2")
        self._theme_row.pack(fill="x", pady=1)
        self._theme_row.pack_propagate(False)
        self._theme_icon = tk.Label(
            self._theme_row,
            text=ICONS["sun"] if p.mode == "dark" else ICONS["moon"],
            font=self._fonts.icon_md,
            fg=p.text_primary,
            bg=p.bg_mica,
            cursor="hand2",
        )
        self._theme_icon.place(x=6, y=0, width=32, height=self.ITEM_H)
        self._theme_label = tk.Label(
            self._theme_row,
            text="Chế độ Sáng" if p.mode == "dark" else "Chế độ Tối",
            font=self._fonts.body,
            fg=p.text_primary,
            bg=p.bg_mica,
            anchor="w",
            cursor="hand2",
        )
        self._theme_label.place(x=44, y=0, relwidth=1.0, width=-50, height=self.ITEM_H)
        for w in (self._theme_row, self._theme_icon, self._theme_label):
            w.bind("<ButtonRelease-1>", lambda _e: self._on_quick_theme_toggle())
            w.bind("<Enter>", lambda _e: self._set_theme_row_bg(self._palette.nav_hover))
            w.bind("<Leave>", lambda _e: self._set_theme_row_bg(self._palette.bg_mica))

        for spec in self._items:
            if spec.footer:
                self._add_item_row(self._footer_list, spec)

        # Sliding Accent pill indicator (floating overlay on left edge of pane)
        self._pill = tk.Frame(self, bg=p.accent, width=3, height=16)
        self.after(20, lambda: self._snap_pill_to(self._selected_key))
        self._refresh_item_styles()

    def _set_theme_row_bg(self, bg: str) -> None:
        self._theme_row.configure(bg=bg)
        self._theme_icon.configure(bg=bg)
        self._theme_label.configure(bg=bg)

    def _add_item_row(self, parent: tk.Frame, spec: NavItemSpec) -> None:
        p = self._palette
        row = tk.Frame(parent, bg=p.bg_mica, height=self.ITEM_H, cursor="hand2")
        row.pack(fill="x", pady=1)
        row.pack_propagate(False)

        icon_lbl = tk.Label(row, text=spec.icon, font=self._fonts.icon_md, fg=p.text_primary, bg=p.bg_mica, cursor="hand2")
        icon_lbl.place(x=6, y=0, width=32, height=self.ITEM_H)

        text_lbl = tk.Label(
            row, text=spec.label, font=self._fonts.body, fg=p.text_primary, bg=p.bg_mica, anchor="w", cursor="hand2"
        )
        text_lbl.place(x=44, y=0, relwidth=1.0, width=-50, height=self.ITEM_H)

        self._item_rows[spec.key] = (row, icon_lbl, text_lbl)

        for w in (row, icon_lbl, text_lbl):
            w.bind("<Enter>", lambda _e, k=spec.key: self._on_item_enter(k))
            w.bind("<Leave>", lambda _e, k=spec.key: self._on_item_leave(k))
            w.bind("<ButtonRelease-1>", lambda _e, k=spec.key: self.select(k, notify=True))

    def _on_item_enter(self, key: str) -> None:
        self._hovered_key = key
        self._refresh_item_styles()

    def _on_item_leave(self, key: str) -> None:
        if self._hovered_key == key:
            self._hovered_key = None
        self._refresh_item_styles()

    def _item_target_pill_y(self, key: str) -> Optional[float]:
        entry = self._item_rows.get(key)
        if not entry:
            return None
        row = entry[0]
        try:
            self.update_idletasks()
            ry = row.winfo_rooty() - self.winfo_rooty()
            return float(ry + (self.ITEM_H - 16) / 2.0)
        except tk.TclError:
            return None

    def _snap_pill_to(self, key: str) -> None:
        ty = self._item_target_pill_y(key)
        if ty is None:
            return
        self._pill_y = ty
        self._pill_h = 16.0
        self._pill.place(x=8, y=int(round(ty)), width=3, height=16)
        self._pill.lift()

    def select(self, key: str, notify: bool = False) -> None:
        if key not in self._item_rows:
            return
        old_key = self._selected_key
        self._selected_key = key
        self._refresh_item_styles()

        ty = self._item_target_pill_y(key)
        if ty is not None:
            sy = self._pill_y if old_key != key else ty
            dist = abs(ty - sy)
            if self._animator.enabled and dist > 2:
                def frame(u: float) -> None:
                    # Subtle WinUI 3 stretch during mid-flight
                    stretch = 10.0 * (4.0 * u * (1.0 - u)) if dist > 16 else 0.0
                    h = 16.0 + stretch
                    y = lerp(sy, ty, u) - stretch / 2.0
                    self._pill_y = lerp(sy, ty, u)
                    self._pill_h = h
                    self._pill.place(x=8, y=int(round(y)), width=3, height=int(round(h)))
                    self._pill.lift()

                self._animator.animate("nav_pill", 220, frame, easing=ease_out_fluent)
            else:
                self._snap_pill_to(key)

        if notify and self._on_select:
            self._on_select(key)

    def _refresh_item_styles(self) -> None:
        p = self._palette
        for key, (row, icon_lbl, text_lbl) in self._item_rows.items():
            if key == self._selected_key:
                bg = p.nav_selected
                font = self._fonts.body_strong
                icon_fg = p.accent
            elif key == self._hovered_key:
                bg = p.nav_hover
                font = self._fonts.body
                icon_fg = p.text_primary
            else:
                bg = p.bg_mica
                font = self._fonts.body
                icon_fg = p.text_primary
            try:
                row.configure(bg=bg)
                icon_lbl.configure(bg=bg, fg=icon_fg)
                text_lbl.configure(bg=bg, fg=p.text_primary, font=font)
            except tk.TclError:
                pass

    @property
    def is_expanded(self) -> bool:
        return self._expanded

    def toggle_compact(self) -> None:
        self.set_expanded(not self._expanded)
        if self._on_manual_toggle:
            self._on_manual_toggle(self._expanded)

    def _set_pane_width(self, width_px: int) -> None:
        if self.winfo_manager() == "place":
            self.place_configure(width=width_px)
        else:
            super(FluentNavPane, self).configure(width=width_px)

    def set_expanded(self, expanded: bool, animate: bool = True) -> None:
        target_state = bool(expanded)
        if target_state == self._expanded and animate:
            return
        self._expanded = target_state
        start_w = self._cur_width
        end_w = float(self.EXPANDED_W if self._expanded else self.COMPACT_W)

        if not self._expanded:
            # Resize content shell once upfront while sliding pane over it
            if self._on_layout_sync is not None and animate and self._animator.enabled:
                self._on_layout_sync(self.COMPACT_W)
            self._brand_frame.place_forget()
            self._theme_label.place_forget()
            for _row, _ic, txt in self._item_rows.values():
                txt.place_forget()
        else:
            self._brand_frame.place(x=54, y=6)
            self._theme_label.place(x=44, y=0, relwidth=1.0, width=-50, height=self.ITEM_H)
            for _row, _ic, txt in self._item_rows.values():
                txt.place(x=44, y=0, relwidth=1.0, width=-50, height=self.ITEM_H)

        try:
            self.lift()
        except tk.TclError:
            pass

        def frame(u: float) -> None:
            w = lerp(start_w, end_w, u)
            self._cur_width = w
            self._set_pane_width(int(round(w)))

        def done() -> None:
            if self._on_layout_sync is not None:
                self._on_layout_sync(int(round(end_w)))
            self._snap_pill_to(self._selected_key)

        if animate and self._animator.enabled:
            self._animator.animate("nav_width", 115, frame, easing=ease_out_fluent, on_complete=done)
        else:
            self._animator.cancel("nav_width")
            frame(1.0)
            done()

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.configure(bg=palette.bg_mica)
        self._hamburger.configure(bg=palette.bg_mica, fg=palette.text_primary)
        self._brand_frame.configure(bg=palette.bg_mica)
        self._brand_text_frame.configure(bg=palette.bg_mica)
        if self._brand_icon_lbl is not None:
            self._brand_icon_lbl.configure(bg=palette.bg_mica)
        self._brand_title.configure(bg=palette.bg_mica, fg=palette.text_primary)
        self._brand_sub.configure(bg=palette.bg_mica, fg=palette.text_tertiary)
        self._main_wrap.configure(bg=palette.bg_mica)
        self._main_list.configure(bg=palette.bg_mica)
        self._footer_div.configure(bg=palette.divider)
        self._footer_list.configure(bg=palette.bg_mica)
        self._pill.configure(bg=palette.accent)
        self._set_theme_row_bg(palette.bg_mica)
        self._theme_icon.configure(
            text=ICONS["sun"] if palette.mode == "dark" else ICONS["moon"],
            fg=palette.text_primary,
        )
        self._theme_label.configure(
            text="Chế độ Sáng" if palette.mode == "dark" else "Chế độ Tối",
            fg=palette.text_primary,
        )
        self._refresh_item_styles()


class ViewportPreviewCanvas(tk.Canvas):
    """Fluent monitor mockup with smooth aspect-ratio morph animation."""

    def __init__(
        self,
        master: tk.Misc,
        palette: ThemePalette,
        fonts: FontSet,
        animator: AnimationEngine,
        height: int = 190,
    ) -> None:
        self._palette = palette
        self._fonts = fonts
        self._animator = animator
        self._anim_key = f"preview_{id(self)}"

        self._nat_w = 1920
        self._nat_h = 1080
        self._tgt_w = 1440
        self._tgt_h = 1080
        self._hz = 144
        self._active = False

        # Animated state
        self._disp_aspect = 1440 / 1080
        self._disp_stretch = (1920 / 1080) / (1440 / 1080)
        self._last_canvas_size = (0, 0)
        self._pending_draw_id: Optional[str] = None

        super().__init__(
            master,
            height=height,
            bg=palette.preview_bg,
            highlightthickness=1,
            highlightbackground=palette.card_border,
            bd=0,
        )
        self.bind("<Configure>", self._on_configure)

    def _on_configure(self, event: tk.Event) -> None:
        sz = (event.width, event.height)
        if sz == self._last_canvas_size or event.width <= 4 or event.height <= 4:
            return
        self._last_canvas_size = sz
        if self._pending_draw_id is not None:
            return
        self._pending_draw_id = self.after(16, self._draw)

    def set_geometry(
        self,
        nat_w: int,
        nat_h: int,
        tgt_w: int,
        tgt_h: int,
        hz: int,
        active: bool = False,
        animate: bool = True,
    ) -> None:
        self._nat_w = max(320, int(nat_w))
        self._nat_h = max(240, int(nat_h))
        self._tgt_w = max(320, int(tgt_w))
        self._tgt_h = max(240, int(tgt_h))
        self._hz = max(1, int(hz))
        self._active = bool(active)

        nat_aspect = self._nat_w / self._nat_h
        tgt_aspect = self._tgt_w / self._tgt_h
        tgt_stretch = nat_aspect / tgt_aspect if tgt_aspect > 0 else 1.0

        start_aspect = self._disp_aspect
        start_stretch = self._disp_stretch

        if not animate or not self._animator.enabled or (abs(start_aspect - tgt_aspect) < 0.002 and abs(start_stretch - tgt_stretch) < 0.002):
            self._disp_aspect = tgt_aspect
            self._disp_stretch = tgt_stretch
            self._draw()
            return

        def frame(u: float) -> None:
            self._disp_aspect = lerp(start_aspect, tgt_aspect, u)
            self._disp_stretch = lerp(start_stretch, tgt_stretch, u)
            self._draw()

        self._animator.animate(self._anim_key, 260, frame, easing=ease_out_fluent)

    def _draw(self) -> None:
        if self._pending_draw_id is not None:
            try:
                self.after_cancel(self._pending_draw_id)
            except tk.TclError:
                pass
            self._pending_draw_id = None
        try:
            if not self.winfo_exists():
                return
            cw = self.winfo_width()
            ch = self.winfo_height()
            if cw <= 4 or ch <= 4:
                return
            cw = max(260, cw)
            ch = max(140, ch)
        except tk.TclError:
            return

        p = self._palette
        self.delete("all")
        self.configure(bg=p.preview_bg, highlightbackground=p.card_border)

        # Monitor dimensions leaving room for stand below
        pad_x = 34
        pad_top = 18
        stand_h = 22
        avail_w = max(120, cw - pad_x * 2)
        avail_h = max(80, ch - pad_top - stand_h - 10)
        nat_aspect = self._nat_w / self._nat_h
        scale = min(avail_w / self._nat_w, avail_h / self._nat_h)
        pw = int(round(self._nat_w * scale))
        ph = int(round(self._nat_h * scale))
        x0 = (cw - pw) // 2
        y0 = pad_top + (avail_h - ph) // 2
        x1, y1 = x0 + pw, y0 + ph

        # Monitor stand (minimal Fluent silhouette)
        neck_w = max(26, pw // 10)
        base_w = max(80, pw // 3)
        cx = cw // 2
        self.create_rectangle(cx - neck_w // 2, y1 + 3, cx + neck_w // 2, y1 + 14, fill=p.preview_bezel, outline="")
        self.create_rectangle(cx - base_w // 2, y1 + 13, cx + base_w // 2, y1 + 18, fill=p.preview_bezel, outline="")

        # Outer bezel
        self.create_rectangle(x0 - 5, y0 - 5, x1 + 5, y1 + 5, fill=p.preview_bezel, outline=p.card_border, width=1)
        # Screen fill
        self.create_rectangle(x0, y0, x1, y1, fill=p.preview_screen, outline="")

        # Subtle grid inside screen
        step = max(20, min(32, ph // 5))
        for gx in range(x0 + step, x1, step):
            self.create_line(gx, y0 + 1, gx, y1 - 1, fill=p.preview_grid)
        for gy in range(y0 + step, y1, step):
            self.create_line(x0 + 1, gy, x1 - 1, gy, fill=p.preview_grid)

        # Unstretched reference box (dashed) when aspect is narrower than native
        if self._disp_aspect < nat_aspect - 0.01:
            inner_w = max(20, int(round(ph * self._disp_aspect)))
            ix0 = x0 + (pw - inner_w) // 2
            self.create_rectangle(
                ix0, y0 + 2, ix0 + inner_w, y1 - 2, outline=p.text_tertiary, dash=(4, 4), width=1
            )

        # Stretched fill outline (Accent or Success when active)
        outline_c = p.success_fg if self._active else p.accent
        self.create_rectangle(x0 + 2, y0 + 2, x1 - 2, y1 - 2, outline=outline_c, width=2)

        # Horizontal stretch arrows in corners if stretched
        if self._disp_stretch > 1.03:
            mid_y = (y0 + y1) // 2
            self.create_text(x0 + 14, mid_y, text="‹", font=self._fonts.subtitle, fill=outline_c)
            self.create_text(x1 - 14, mid_y, text="›", font=self._fonts.subtitle, fill=outline_c)

        # Central readout
        self.create_text(
            cx,
            (y0 + y1) // 2 - 11,
            text=f"{self._tgt_w} × {self._tgt_h}  @  {self._hz} Hz",
            font=(self._fonts.mono_family, 13, "bold"),
            fill=p.text_primary,
        )
        status_label = "Full-screen Stretched (Không viền đen)" if self._disp_stretch > 1.02 else "Tỉ lệ gốc (Native)"
        self.create_text(
            cx,
            (y0 + y1) // 2 + 13,
            text=f"Độ giãn ngang: {self._disp_stretch:.2f}x  |  {status_label}",
            font=self._fonts.body,
            fill=outline_c if self._disp_stretch > 1.02 else p.text_secondary,
        )

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._draw()


class FluentThemePreviewCard(tk.Canvas):
    """Windows 11 Personalization style theme selector card (System / Light / Dark)."""

    CARD_W = 178
    CARD_H = 120

    def __init__(
        self,
        master: tk.Misc,
        palette: ThemePalette,
        fonts: FontSet,
        animator: AnimationEngine,
        mode_value: str,  # "system" | "light" | "dark"
        label: str,
        selected: bool,
        on_select: Callable[[str], None],
    ) -> None:
        self._palette = palette
        self._fonts = fonts
        self._animator = animator
        self._mode_value = mode_value
        self._label = label
        self._selected = selected
        self._on_select = on_select
        self._hovered = False
        self._img_ref = None

        super().__init__(
            master,
            width=self.CARD_W,
            height=self.CARD_H,
            bg=_parent_bg(master, palette.card_bg),
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<ButtonRelease-1>", lambda _e: self._on_select(self._mode_value))
        self._redraw()

    def set_selected(self, selected: bool) -> None:
        self._selected = bool(selected)
        self._redraw()

    def _set_hover(self, hovered: bool) -> None:
        self._hovered = hovered
        self._redraw()

    def _redraw(self) -> None:
        p = self._palette
        surf = _parent_bg(self, p.card_bg)
        super().configure(bg=surf)
        self.delete("all")

        border = p.accent if self._selected else (p.control_border if not self._hovered else p.text_tertiary)
        bw = 2.0 if self._selected else 1.0
        fill = p.card_hover if (self._hovered and not self._selected) else p.card_bg_secondary
        self._img_ref = render_rounded_rect(
            self.CARD_W, self.CARD_H, 8, fill=fill, border=border, bg=surf, border_width=bw, master=self
        )
        self.create_image(0, 0, anchor="nw", image=self._img_ref)

        # Mini window mockup inside card
        mx0, my0, mx1, my1 = 16, 14, self.CARD_W - 16, self.CARD_H - 36
        mid = (mx0 + mx1) // 2

        if self._mode_value == "system":
            # Left half light, right half dark
            self.create_rectangle(mx0, my0, mid, my1, fill="#F3F3F3", outline="#D6D6D6")
            self.create_rectangle(mx0 + 6, my0 + 14, mid - 2, my1 - 6, fill="#FFFFFF", outline="#E5E5E5")
            self.create_rectangle(mid, my0, mx1, my1, fill="#202020", outline="#363636")
            self.create_rectangle(mid + 2, my0 + 14, mx1 - 6, my1 - 6, fill="#2B2B2B", outline="#3A3A3A")
            # Tiny accent bars
            self.create_rectangle(mx0 + 12, my0 + 24, mid - 8, my0 + 29, fill="#005FB8", outline="")
            self.create_rectangle(mid + 8, my0 + 24, mx1 - 12, my0 + 29, fill="#60CDFF", outline="")
        elif self._mode_value == "light":
            self.create_rectangle(mx0, my0, mx1, my1, fill="#F3F3F3", outline="#D6D6D6")
            self.create_rectangle(mx0 + 30, my0 + 12, mx1 - 6, my1 - 6, fill="#FFFFFF", outline="#E5E5E5")
            self.create_rectangle(mx0 + 6, my0 + 14, mx0 + 24, my0 + 19, fill="#C8C8C8", outline="")
            self.create_rectangle(mx0 + 6, my0 + 24, mx0 + 22, my0 + 29, fill="#D8D8D8", outline="")
            self.create_rectangle(mx0 + 38, my0 + 22, mx0 + 82, my0 + 28, fill="#005FB8", outline="")
            self.create_rectangle(mx0 + 38, my0 + 36, mx1 - 16, my0 + 48, fill="#F3F3F3", outline="#E5E5E5")
        else:
            self.create_rectangle(mx0, my0, mx1, my1, fill="#202020", outline="#363636")
            self.create_rectangle(mx0 + 30, my0 + 12, mx1 - 6, my1 - 6, fill="#2B2B2B", outline="#3A3A3A")
            self.create_rectangle(mx0 + 6, my0 + 14, mx0 + 24, my0 + 19, fill="#505050", outline="")
            self.create_rectangle(mx0 + 6, my0 + 24, mx0 + 22, my0 + 29, fill="#404040", outline="")
            self.create_rectangle(mx0 + 38, my0 + 22, mx0 + 82, my0 + 28, fill="#60CDFF", outline="")
            self.create_rectangle(mx0 + 38, my0 + 36, mx1 - 16, my0 + 48, fill="#242424", outline="#3A3A3A")

        # Checkmark badge when selected
        if self._selected:
            bx, by = self.CARD_W - 22, 16
            self.create_oval(bx - 8, by - 8, bx + 8, by + 8, fill=p.accent, outline="")
            self.create_text(bx, by, text=ICONS["check"], font=(self._fonts.icon_family, 8), fill=p.text_on_accent)

        self.create_text(
            self.CARD_W // 2,
            self.CARD_H - 17,
            text=self._label,
            font=self._fonts.body_strong if self._selected else self._fonts.body,
            fill=p.text_primary,
        )

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._redraw()


_OPEN_DROPDOWN: Optional["FluentDropdown"] = None


def _truncate_text(widget: tk.Misc, text: str, font_spec: Tuple, max_px: int) -> str:
    if not text or max_px <= 16:
        return ""
    if _measure_text(widget, text, font_spec) <= max_px:
        return text
    ellipsis = "…"
    lo, hi = 0, len(text)
    best = ""
    while lo <= hi:
        mid = (lo + hi) // 2
        cand = text[:mid].rstrip() + ellipsis
        if _measure_text(widget, cand, font_spec) <= max_px:
            best = cand
            lo = mid + 1
        else:
            hi = mid - 1
    return best or ellipsis


class FluentDropdown(tk.Canvas):
    """WinUI 3 ComboBox replacement with rounded trigger and borderless floating popup."""

    ITEM_H = 34
    MAX_VISIBLE = 8

    def __init__(
        self,
        master: tk.Misc,
        palette: ThemePalette,
        fonts: FontSet,
        animator: AnimationEngine,
        textvariable: Optional[tk.StringVar] = None,
        values: Sequence[str] = (),
        width: int = 260,
        height: int = 32,
        on_select: Optional[Callable[[], None]] = None,
        bg_surface: Optional[str] = None,
    ) -> None:
        self._palette = palette
        self._fonts = fonts
        self._animator = animator
        self._var = textvariable
        self._values: List[str] = list(values)
        self._value: str = textvariable.get() if textvariable is not None else ""
        self._width = int(width)
        self._height = int(height)
        self._on_select = on_select
        self._bg_surface = bg_surface
        self._hover_t = 0.0
        self._focused = False
        self._img_ref = None
        self._drawn_size = (0, 0)
        self._anim_key = f"dd_{id(self)}"
        self._popup_anim_key = f"dd_pop_{id(self)}"

        self._popup: Optional[tk.Toplevel] = None
        self._popup_canvas: Optional[tk.Canvas] = None
        self._popup_scroll_y = 0.0
        self._popup_hover_idx = -1
        self._popup_rows: List[Tuple[tk.Frame, tk.Frame, tk.Label]] = []
        self._popup_vp: Optional[tk.Frame] = None
        self._popup_inner: Optional[tk.Frame] = None
        self._popup_target_h = 0
        self._popup_w = 0
        self._trace_id: Optional[str] = None

        surf = bg_surface or _parent_bg(master, palette.card_bg)
        super().__init__(
            master,
            width=self._width,
            height=self._height,
            bg=surf,
            highlightthickness=0,
            bd=0,
            takefocus=1,
            cursor="hand2",
        )

        if self._var is not None:
            self._trace_id = self._var.trace_add("write", self._on_var_changed)

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonRelease-1>", lambda _e: self.toggle_popup())
        self.bind("<FocusIn>", lambda _e: self._set_focus(True))
        self.bind("<FocusOut>", lambda _e: self._set_focus(False))
        self.bind("<Return>", lambda _e: self._open_popup())
        self.bind("<space>", lambda _e: self._open_popup())
        self.bind("<Down>", lambda _e: self._open_popup())
        self.bind("<Configure>", self._on_configure)
        self.bind("<Destroy>", self._on_destroy)

        self._redraw()

    def _on_destroy(self, _e: tk.Event) -> None:
        self.close_popup()
        if self._var is not None and self._trace_id is not None:
            try:
                self._var.trace_remove("write", self._trace_id)
            except Exception:
                pass
            self._trace_id = None

    def _on_var_changed(self, *_args) -> None:
        if self._var is None:
            return
        try:
            self._value = self._var.get()
        except Exception:
            return
        self._redraw()

    def _set_focus(self, focused: bool) -> None:
        self._focused = focused
        self._redraw()

    def _on_configure(self, event: tk.Event) -> None:
        sz = (event.width, event.height)
        if sz != self._drawn_size and event.width > 4 and event.height > 4:
            self._redraw()

    def _on_enter(self, _e: tk.Event) -> None:
        start = self._hover_t

        def frame(u: float) -> None:
            self._hover_t = lerp(start, 1.0, u)
            self._redraw()

        self._animator.animate(self._anim_key, 100, frame, easing=ease_out_fluent)

    def _on_leave(self, _e: tk.Event) -> None:
        start = self._hover_t

        def frame(u: float) -> None:
            self._hover_t = lerp(start, 0.0, u)
            self._redraw()

        self._animator.animate(self._anim_key, 130, frame, easing=ease_out_fluent)

    def __setitem__(self, key: str, value) -> None:
        if key == "values":
            self._values = list(value) if value is not None else []
            self._redraw()
            return
        super().__setitem__(key, value)

    def __getitem__(self, key: str):
        if key == "values":
            return tuple(self._values)
        return super().__getitem__(key)

    def get(self) -> str:
        if self._var is not None:
            try:
                return str(self._var.get())
            except Exception:
                pass
        return self._value

    def set(self, value: str) -> None:
        self._value = str(value)
        if self._var is not None:
            self._var.set(self._value)
        self._redraw()

    def current(self, newindex: Optional[int] = None) -> int:
        if newindex is not None:
            idx = int(newindex)
            if 0 <= idx < len(self._values):
                self.set(self._values[idx])
                return idx
            return -1
        cur_val = self.get()
        try:
            return self._values.index(cur_val)
        except ValueError:
            return -1

    def _redraw(self) -> None:
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return

        p = self._palette
        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 4:
            w = self._width
        if h <= 4:
            h = self._height
        self._drawn_size = (w, h)
        surf = self._bg_surface or _parent_bg(self, p.card_bg)
        super().configure(bg=surf)

        is_open = self._popup is not None
        fill = lerp_color(p.control_input_bg, p.control_hover, self._hover_t) if not is_open else p.control_hover
        border = p.accent if (is_open or self._focused) else p.control_border
        bw = 2.0 if (is_open or self._focused) else 1.0

        self.delete("all")
        self._img_ref = render_rounded_rect(w, h, 5, fill=fill, border=border, bg=surf, border_width=bw, master=self)
        self.create_image(0, 0, anchor="nw", image=self._img_ref)

        display_txt = _truncate_text(self, self.get(), self._fonts.body, max(20, w - 42))
        self.create_text(
            12,
            h / 2.0,
            text=display_txt,
            font=self._fonts.body,
            fill=p.text_primary if display_txt else p.text_tertiary,
            anchor="w",
        )
        chev = ICONS["chevron_up"] if is_open else ICONS["chevron_down"]
        self.create_text(
            w - 16,
            h / 2.0,
            text=chev,
            font=(self._fonts.icon_family, 9),
            fill=p.text_secondary,
            anchor="center",
        )

    def toggle_popup(self) -> None:
        if self._popup is not None:
            self.close_popup()
        else:
            self._open_popup()

    def _open_popup(self) -> None:
        global _OPEN_DROPDOWN
        if _OPEN_DROPDOWN is not None and _OPEN_DROPDOWN is not self:
            _OPEN_DROPDOWN.close_popup()
        if self._popup is not None or not self._values:
            return
        try:
            if not self.winfo_exists():
                return
            self.update_idletasks()
        except tk.TclError:
            return

        _OPEN_DROPDOWN = self
        p = self._palette
        widest = max((_measure_text(self, v, self._fonts.body) for v in self._values), default=120)
        trig_w = max(self._width, self.winfo_width())
        popup_w = min(540, max(trig_w, widest + 48))
        visible = min(len(self._values), self.MAX_VISIBLE)
        content_h = len(self._values) * self.ITEM_H
        target_h = visible * self.ITEM_H + 10

        scr_w = self.winfo_screenwidth()
        scr_h = self.winfo_screenheight()
        rx = self.winfo_rootx()
        ry = self.winfo_rooty()
        trig_h = max(self._height, self.winfo_height())

        pos_x = max(6, min(scr_w - popup_w - 6, rx))
        if ry + trig_h + 4 + target_h <= scr_h - 16:
            pos_y = ry + trig_h + 4
        else:
            pos_y = max(6, ry - target_h - 4)

        popup = tk.Toplevel(self)
        popup.overrideredirect(True)
        popup.attributes("-topmost", True)
        popup.configure(bg=p.control_border)
        setattr(popup, "_is_dropdown_popup", True)
        self._popup = popup
        self._popup_target_h = target_h
        self._popup_w = popup_w
        self._popup_scroll_y = 0.0
        self._popup_hover_idx = max(0, self.current())

        outer = tk.Frame(popup, bg=p.card_bg, padx=4, pady=4)
        outer.pack(fill="both", expand=True, padx=1, pady=1)

        vp = tk.Frame(outer, bg=p.card_bg)
        vp.pack(fill="both", expand=True)
        inner = tk.Frame(vp, bg=p.card_bg)
        inner.place(x=0, y=0, relwidth=1.0)
        self._popup_vp = vp
        self._popup_inner = inner
        self._popup_rows = []

        cur_idx = self.current()
        for i, val in enumerate(self._values):
            row = tk.Frame(inner, bg=p.card_bg, height=self.ITEM_H, cursor="hand2")
            row.pack(fill="x")
            row.pack_propagate(False)

            pill = tk.Frame(row, bg=p.accent if i == cur_idx else p.card_bg, width=3, height=16)
            pill.place(x=4, y=(self.ITEM_H - 16) // 2, width=3, height=16)

            display_val = _truncate_text(popup, val, self._fonts.body_strong if i == cur_idx else self._fonts.body, popup_w - 38)
            lbl = tk.Label(
                row,
                text=display_val,
                font=self._fonts.body_strong if i == cur_idx else self._fonts.body,
                fg=p.text_primary,
                bg=p.card_bg,
                anchor="w",
                cursor="hand2",
            )
            lbl.place(x=14, y=0, relwidth=1.0, width=-22, height=self.ITEM_H)
            self._popup_rows.append((row, pill, lbl))

            for w in (row, pill, lbl):
                w.bind("<Enter>", lambda _e, idx=i: self._set_popup_hover(idx))
                w.bind("<ButtonRelease-1>", lambda _e, idx=i: self._choose_index(idx))
                if content_h > visible * self.ITEM_H:
                    w.bind("<MouseWheel>", self._on_popup_wheel, add="+")

        self._refresh_popup_rows()

        if content_h > visible * self.ITEM_H:
            popup.bind("<MouseWheel>", self._on_popup_wheel, add="+")
            # Scroll so selected item is visible
            sel_y = max(0, cur_idx * self.ITEM_H - (visible // 2) * self.ITEM_H)
            max_s = max(0, content_h - (target_h - 10))
            self._popup_scroll_y = float(min(max_s, sel_y))
            inner.place_configure(y=-int(round(self._popup_scroll_y)))

        popup.bind("<ButtonPress-1>", self._on_popup_click_outside, add="+")
        popup.bind("<Escape>", lambda _e: self.close_popup())
        popup.bind("<Up>", lambda _e: self._move_popup_hover(-1))
        popup.bind("<Down>", lambda _e: self._move_popup_hover(1))
        popup.bind("<Return>", lambda _e: self._choose_index(self._popup_hover_idx))

        start_h = max(24, int(round(target_h * 0.55)))

        def frame(u: float) -> None:
            if self._popup is not popup:
                return
            ch = int(round(lerp(start_h, target_h, u)))
            popup.geometry(f"{popup_w}x{ch}+{pos_x}+{pos_y}")

        self._animator.animate(self._popup_anim_key, 100, frame, easing=ease_out_fluent)
        try:
            popup.focus_force()
            popup.grab_set()
        except tk.TclError:
            pass
        self._redraw()

    def _on_popup_click_outside(self, event: tk.Event) -> None:
        if self._popup is None:
            return
        try:
            px, py = self._popup.winfo_rootx(), self._popup.winfo_rooty()
            pw, ph = self._popup.winfo_width(), self._popup.winfo_height()
            if not (px <= event.x_root <= px + pw and py <= event.y_root <= py + ph):
                self.close_popup()
        except tk.TclError:
            self.close_popup()

    def _on_popup_wheel(self, event: tk.Event) -> str:
        if self._popup_inner is None or self._popup is None:
            return "break"
        content_h = len(self._values) * self.ITEM_H
        vp_h = max(self.ITEM_H, self._popup_target_h - 10)
        max_s = max(0.0, float(content_h - vp_h))
        delta = -(event.delta / 120.0) * (self.ITEM_H * 1.5)
        self._popup_scroll_y = max(0.0, min(max_s, self._popup_scroll_y + delta))
        self._popup_inner.place_configure(y=-int(round(self._popup_scroll_y)))
        return "break"

    def _move_popup_hover(self, delta: int) -> None:
        if not self._values:
            return
        nxt = max(0, min(len(self._values) - 1, self._popup_hover_idx + delta))
        self._set_popup_hover(nxt)

    def _set_popup_hover(self, idx: int) -> None:
        self._popup_hover_idx = idx
        self._refresh_popup_rows()

    def _refresh_popup_rows(self) -> None:
        p = self._palette
        cur_idx = self.current()
        for i, (row, pill, lbl) in enumerate(self._popup_rows):
            if i == cur_idx:
                bg = p.nav_selected if i != self._popup_hover_idx else p.control_hover
                pill_bg = p.accent
                font = self._fonts.body_strong
            elif i == self._popup_hover_idx:
                bg = p.nav_hover
                pill_bg = bg
                font = self._fonts.body
            else:
                bg = p.card_bg
                pill_bg = bg
                font = self._fonts.body
            try:
                row.configure(bg=bg)
                pill.configure(bg=pill_bg)
                lbl.configure(bg=bg, font=font, fg=p.text_primary)
            except tk.TclError:
                pass

    def _choose_index(self, idx: int) -> None:
        if not (0 <= idx < len(self._values)):
            self.close_popup()
            return
        val = self._values[idx]
        self.set(val)
        self.close_popup()
        if self._on_select is not None:
            self._on_select()
        try:
            self.event_generate("<<ComboboxSelected>>")
        except tk.TclError:
            pass

    def close_popup(self) -> None:
        global _OPEN_DROPDOWN
        self._animator.cancel(self._popup_anim_key)
        popup = self._popup
        self._popup = None
        self._popup_rows = []
        self._popup_vp = None
        self._popup_inner = None
        if _OPEN_DROPDOWN is self:
            _OPEN_DROPDOWN = None
        if popup is not None:
            try:
                popup.grab_release()
            except Exception:
                pass
            try:
                if popup.winfo_exists():
                    popup.destroy()
            except tk.TclError:
                pass
        self._redraw()

    def apply_theme(self, palette: ThemePalette, bg_surface: Optional[str] = None) -> None:
        self.close_popup()
        self._palette = palette
        if bg_surface is not None:
            self._bg_surface = bg_surface
        self._redraw()


class FluentStatusFooter(tk.Frame):
    """Always-visible 2-line activity status bar pinned at the bottom of the app."""

    HEIGHT = 54

    def __init__(
        self,
        master: tk.Misc,
        palette: ThemePalette,
        fonts: FontSet,
        animator: AnimationEngine,
        on_open_logs: Callable[[], None],
    ) -> None:
        super().__init__(master, bg=palette.card_bg_secondary, height=self.HEIGHT)
        self.pack_propagate(False)
        self._palette = palette
        self._fonts = fonts
        self._animator = animator
        self._anim_key = f"footer_flash_{id(self)}"
        self._entries: List[Tuple[str, str, str]] = [("", "INFO", "Sẵn sàng.")]

        self._top_div = tk.Frame(self, bg=palette.divider, height=1)
        self._top_div.pack(fill="x")

        body = tk.Frame(self, bg=palette.card_bg_secondary)
        body.pack(fill="both", expand=True)
        self._body = body

        self._accent_bar = tk.Frame(body, bg=palette.info_fg, width=3)
        self._accent_bar.pack(side="left", fill="y", pady=8, padx=(10, 10))

        self._lines_frame = tk.Frame(body, bg=palette.card_bg_secondary)
        self._lines_frame.pack(side="left", fill="both", expand=True, pady=6)

        self._row1 = tk.Frame(self._lines_frame, bg=palette.card_bg_secondary)
        self._row1.pack(fill="x", anchor="w")
        self._icon1 = tk.Label(self._row1, text=ICONS["info"], font=(fonts.icon_family, 9), fg=palette.info_fg, bg=palette.card_bg_secondary, width=2)
        self._icon1.pack(side="left")
        self._text1 = tk.Label(self._row1, text="Sẵn sàng.", font=fonts.body, fg=palette.text_primary, bg=palette.card_bg_secondary, anchor="w")
        self._text1.pack(side="left", fill="x", expand=True)

        self._row2 = tk.Frame(self._lines_frame, bg=palette.card_bg_secondary)
        self._row2.pack(fill="x", anchor="w", pady=(1, 0))
        self._icon2 = tk.Label(self._row2, text="", font=(fonts.icon_family, 8), fg=palette.text_tertiary, bg=palette.card_bg_secondary, width=2)
        self._icon2.pack(side="left")
        self._text2 = tk.Label(self._row2, text="", font=fonts.caption, fg=palette.text_secondary, bg=palette.card_bg_secondary, anchor="w")
        self._text2.pack(side="left", fill="x", expand=True)

        self._logs_btn = FluentButton(
            body,
            palette,
            fonts,
            animator,
            text="Nhật ký",
            icon=ICONS["logs"],
            variant="subtle",
            height=28,
            padx=10,
            command=on_open_logs,
            bg_surface=palette.card_bg_secondary,
        )
        self._logs_btn.pack(side="right", padx=(10, 14), pady=12)
        self._last_w = 0
        self.bind("<Configure>", self._on_configure)

        self._render_entries()

    def _on_configure(self, event: tk.Event) -> None:
        if event.width != self._last_w and event.width > 120:
            self._last_w = event.width
            self._render_entries()

    def _level_visuals(self, level: str) -> Tuple[str, str, str]:
        p = self._palette
        lvl = (level or "INFO").upper()
        if lvl == "SUCCESS":
            return ICONS["check"], p.success_fg, p.success_bg
        if lvl == "WARNING":
            return ICONS["warning"], p.warning_fg, p.warning_bg
        if lvl == "ERROR":
            return ICONS["error"], p.error_fg, p.error_bg
        return ICONS["info"], p.info_fg, p.info_bg

    @staticmethod
    def _format_line(ts: str, msg: str) -> str:
        clean = " ".join((msg or "").splitlines()).strip()
        if ts:
            return f"[{ts}] {clean}"
        return clean

    def push_message(self, ts: str, level: str, msg: str, flash: bool = True) -> None:
        self._entries.insert(0, (ts, (level or "INFO").upper(), msg))
        self._entries = self._entries[:2]
        self._render_entries()
        if flash and self._animator.enabled:
            _ic, _fg, tint = self._level_visuals(level)
            base_bg = self._palette.card_bg_secondary

            def frame(u: float) -> None:
                c = lerp_color(tint, base_bg, u)
                try:
                    self._row1.configure(bg=c)
                    self._icon1.configure(bg=c)
                    self._text1.configure(bg=c)
                except tk.TclError:
                    pass

            self._animator.animate(self._anim_key, 280, frame, easing=ease_out_fluent)

    def set_messages(self, entries: List[Tuple[str, str, str]]) -> None:
        if not entries:
            self._entries = [("", "INFO", "Sẵn sàng.")]
        else:
            self._entries = list(reversed(entries[-2:]))
        self._render_entries()

    def _render_entries(self) -> None:
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        max_px = max(220, (self.winfo_width() or 860) - 180)
        e1 = self._entries[0] if self._entries else ("", "INFO", "Sẵn sàng.")
        ic1, fg1, _bg1 = self._level_visuals(e1[1])
        self._accent_bar.configure(bg=fg1)
        self._icon1.configure(text=ic1, fg=fg1)
        self._text1.configure(text=_truncate_text(self, self._format_line(e1[0], e1[2]), self._fonts.body, max_px), fg=self._palette.text_primary)

        if len(self._entries) > 1:
            e2 = self._entries[1]
            ic2, fg2, _bg2 = self._level_visuals(e2[1])
            self._icon2.configure(text=ic2, fg=fg2)
            self._text2.configure(text=_truncate_text(self, self._format_line(e2[0], e2[2]), self._fonts.caption, max_px), fg=self._palette.text_secondary)
        else:
            self._icon2.configure(text="")
            self._text2.configure(text="")

    def apply_theme(self, palette: ThemePalette) -> None:
        self._animator.cancel(self._anim_key)
        self._palette = palette
        bg = palette.card_bg_secondary
        self.configure(bg=bg)
        self._top_div.configure(bg=palette.divider)
        self._body.configure(bg=bg)
        self._lines_frame.configure(bg=bg)
        self._row1.configure(bg=bg)
        self._row2.configure(bg=bg)
        self._icon1.configure(bg=bg)
        self._text1.configure(bg=bg)
        self._icon2.configure(bg=bg)
        self._text2.configure(bg=bg)
        self._logs_btn.apply_theme(palette, bg)
        self._render_entries()
