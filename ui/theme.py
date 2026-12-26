from __future__ import annotations

import ctypes
import sys
import tkinter as tk
import tkinter.font as tkfont
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Dict, Tuple


@dataclass(frozen=True)
class ThemePalette:
    mode: str
    # Surfaces
    bg_mica: str
    bg_content: str
    bg_content_border: str
    card_bg: str
    card_bg_secondary: str
    card_hover: str
    card_pressed: str
    card_border: str
    # Controls
    control_bg: str
    control_hover: str
    control_pressed: str
    control_input_bg: str
    control_border: str
    divider: str
    # Navigation
    nav_hover: str
    nav_selected: str
    # Typography
    text_primary: str
    text_secondary: str
    text_tertiary: str
    text_disabled: str
    # Accent
    accent: str
    accent_hover: str
    accent_pressed: str
    text_on_accent: str
    accent_text: str
    # Toggle Switch (OFF state)
    toggle_off_bg: str
    toggle_off_border: str
    toggle_off_thumb: str
    # Semantic status
    success_fg: str
    success_bg: str
    warning_fg: str
    warning_bg: str
    error_fg: str
    error_bg: str
    info_fg: str
    info_bg: str
    # Danger button
    danger_bg: str
    danger_hover: str
    danger_pressed: str
    text_on_danger: str
    # Preview canvas
    preview_bg: str
    preview_bezel: str
    preview_screen: str
    preview_grid: str
    # Log console
    log_bg: str
    log_info: str
    log_success: str
    log_warning: str
    log_error: str
    # Scrollbar
    scrollbar_track: str
    scrollbar_thumb: str
    scrollbar_thumb_hover: str


DARK_PALETTE = ThemePalette(
    mode="dark",
    bg_mica="#202020",
    bg_content="#242424",
    bg_content_border="#303030",
    card_bg="#2B2B2B",
    card_bg_secondary="#262626",
    card_hover="#323232",
    card_pressed="#282828",
    card_border="#363636",
    control_bg="#313131",
    control_hover="#3A3A3A",
    control_pressed="#292929",
    control_input_bg="#1E1E1E",
    control_border="#424242",
    divider="#353535",
    nav_hover="#2D2D2D",
    nav_selected="#2F2F2F",
    text_primary="#FFFFFF",
    text_secondary="#CFCFCF",
    text_tertiary="#9E9E9E",
    text_disabled="#727272",
    accent="#60CDFF",
    accent_hover="#52BCEA",
    accent_pressed="#44A8D6",
    text_on_accent="#000000",
    accent_text="#99EBFF",
    toggle_off_bg="#272727",
    toggle_off_border="#9A9A9A",
    toggle_off_thumb="#CFCFCF",
    success_fg="#6CCB5F",
    success_bg="#263826",
    warning_fg="#FCE100",
    warning_bg="#433519",
    error_fg="#FF99A4",
    error_bg="#442726",
    info_fg="#60CDFF",
    info_bg="#223342",
    danger_bg="#C42B1C",
    danger_hover="#D13B2C",
    danger_pressed="#A62317",
    text_on_danger="#FFFFFF",
    preview_bg="#1B1B1B",
    preview_bezel="#333333",
    preview_screen="#23262E",
    preview_grid="#2D313B",
    log_bg="#1B1B1B",
    log_info="#B8B8B8",
    log_success="#6CCB5F",
    log_warning="#FCE100",
    log_error="#FF99A4",
    scrollbar_track="#242424",
    scrollbar_thumb="#4A4A4A",
    scrollbar_thumb_hover="#666666",
)


LIGHT_PALETTE = ThemePalette(
    mode="light",
    bg_mica="#F3F3F3",
    bg_content="#F9F9F9",
    bg_content_border="#E5E5E5",
    card_bg="#FFFFFF",
    card_bg_secondary="#FBFBFB",
    card_hover="#F6F6F6",
    card_pressed="#EFEFEF",
    card_border="#E5E5E5",
    control_bg="#FBFBFB",
    control_hover="#F3F3F3",
    control_pressed="#EAEAEA",
    control_input_bg="#FFFFFF",
    control_border="#D6D6D6",
    divider="#E5E5E5",
    nav_hover="#EAEAEA",
    nav_selected="#E8E8E8",
    text_primary="#1A1A1A",
    text_secondary="#5C5C5C",
    text_tertiary="#6E6E6E",
    text_disabled="#9E9E9E",
    accent="#005FB8",
    accent_hover="#196EC0",
    accent_pressed="#004C94",
    text_on_accent="#FFFFFF",
    accent_text="#003E92",
    toggle_off_bg="#F3F3F3",
    toggle_off_border="#767676",
    toggle_off_thumb="#5C5C5C",
    success_fg="#0F7B0F",
    success_bg="#DFF6DD",
    warning_fg="#8A5000",
    warning_bg="#FFF4CE",
    error_fg="#C42B1C",
    error_bg="#FDE7E9",
    info_fg="#005FB8",
    info_bg="#EBF3FC",
    danger_bg="#C42B1C",
    danger_hover="#B12618",
    danger_pressed="#971E12",
    text_on_danger="#FFFFFF",
    preview_bg="#F0F2F5",
    preview_bezel="#D4D8DF",
    preview_screen="#FFFFFF",
    preview_grid="#E5E9F0",
    log_bg="#FFFFFF",
    log_info="#555555",
    log_success="#0F7B0F",
    log_warning="#8A5000",
    log_error="#C42B1C",
    scrollbar_track="#F9F9F9",
    scrollbar_thumb="#C6C6C6",
    scrollbar_thumb_hover="#9E9E9E",
)


# Official Windows 11 Segoe Fluent Icons / Segoe MDL2 Assets glyphs
ICONS: Dict[str, str] = {
    "home": "\uE80F",
    "display": "\uE7F4",
    "pipeline": "\uE9D9",
    "valorant": "\uE7FC",
    "logs": "\uE81C",
    "appearance": "\uE790",
    "menu": "\uE700",
    "sun": "\uE706",
    "moon": "\uE708",
    "refresh": "\uE72C",
    "play": "\uE768",
    "restore": "\uE777",
    "chevron_down": "\uE70D",
    "chevron_up": "\uE70E",
    "chevron_right": "\uE76C",
    "check": "\uE73E",
    "warning": "\uE7BA",
    "error": "\uEA39",
    "info": "\uE946",
    "shield": "\uEA18",
    "folder": "\uE8B7",
    "delete": "\uE74D",
    "add": "\uE710",
    "edit": "\uE70F",
    "keyboard": "\uE765",
    "mouse": "\uE962",
    "diagnostic": "\uE950",
    "external": "\uE8A7",
    "settings": "\uE713",
    "bolt": "\uE945",
    "reset": "\uE7A7",
}


@dataclass(frozen=True)
class FontSet:
    display_family: str
    text_family: str
    mono_family: str
    icon_family: str
    page_title: Tuple[str, int, str]
    subtitle: Tuple[str, int, str]
    section: Tuple[str, int, str]
    body_strong: Tuple[str, int, str]
    body: Tuple[str, int]
    caption: Tuple[str, int]
    mono: Tuple[str, int]
    mono_bold: Tuple[str, int, str]
    icon_sm: Tuple[str, int]
    icon_md: Tuple[str, int]
    icon_lg: Tuple[str, int]


def resolve_fonts(root: tk.Misc) -> FontSet:
    try:
        available = set(tkfont.families(root))
    except Exception:
        available = set()

    def pick(candidates: Tuple[str, ...], fallback: str) -> str:
        for name in candidates:
            if name in available:
                return name
        return fallback

    display_fam = pick(("Segoe UI Variable Display", "Segoe UI"), "Segoe UI")
    text_fam = pick(("Segoe UI Variable Text", "Segoe UI"), "Segoe UI")
    mono_fam = pick(("Cascadia Mono", "Consolas"), "Consolas")
    icon_fam = pick(("Segoe Fluent Icons", "Segoe MDL2 Assets", "Segoe UI Symbol"), "Segoe UI Symbol")

    return FontSet(
        display_family=display_fam,
        text_family=text_fam,
        mono_family=mono_fam,
        icon_family=icon_fam,
        page_title=(display_fam, 20, "bold"),
        subtitle=(display_fam, 13, "bold"),
        section=(text_fam, 10, "bold"),
        body_strong=(text_fam, 10, "bold"),
        body=(text_fam, 9),
        caption=(text_fam, 8),
        mono=(mono_fam, 9),
        mono_bold=(mono_fam, 9, "bold"),
        icon_sm=(icon_fam, 11),
        icon_md=(icon_fam, 14),
        icon_lg=(icon_fam, 16),
    )


def hex_to_rgb(color: str) -> Tuple[int, int, int]:
    c = color.strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        return (0, 0, 0)
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))


def _relative_luminance(hex_color: str) -> float:
    r, g, b = hex_to_rgb(hex_color)

    def channel(val: int) -> float:
        s = val / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast_ratio(hex1: str, hex2: str) -> float:
    l1 = _relative_luminance(hex1)
    l2 = _relative_luminance(hex2)
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def interpolate_palette(p1: ThemePalette, p2: ThemePalette, t: float) -> ThemePalette:
    """Linearly interpolate all color fields between two palettes for smooth cross-fade."""
    clamped = max(0.0, min(1.0, float(t)))
    if clamped <= 0.0:
        return p1
    if clamped >= 1.0:
        return p2
    kwargs: Dict[str, str] = {}
    for f in fields(ThemePalette):
        if f.name == "mode":
            kwargs[f.name] = p2.mode if clamped >= 0.5 else p1.mode
            continue
        c1 = hex_to_rgb(getattr(p1, f.name))
        c2 = hex_to_rgb(getattr(p2, f.name))
        r = int(round(c1[0] + (c2[0] - c1[0]) * clamped))
        g = int(round(c1[1] + (c2[1] - c1[1]) * clamped))
        b = int(round(c1[2] + (c2[2] - c1[2]) * clamped))
        kwargs[f.name] = f"#{r:02X}{g:02X}{b:02X}"
    return ThemePalette(**kwargs)


def detect_windows_theme() -> str:
    """Read Windows AppsUseLightTheme registry preference. Defaults to 'dark'."""
    if sys.platform != "win32":
        return "dark"
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return "light" if int(val) == 1 else "dark"
    except Exception:
        return "dark"


def resolve_palette(theme_mode: str) -> ThemePalette:
    mode = (theme_mode or "system").lower()
    if mode == "system":
        mode = detect_windows_theme()
    return LIGHT_PALETTE if mode == "light" else DARK_PALETTE


def detect_windows_animations_enabled() -> bool:
    """Query Windows SPI_GETCLIENTAREAANIMATION preference. Defaults to True."""
    if sys.platform != "win32":
        return True
    try:
        spi_get_client_area_animation = 0x1042
        enabled = ctypes.c_int(1)
        ok = ctypes.windll.user32.SystemParametersInfoW(
            spi_get_client_area_animation, 0, ctypes.byref(enabled), 0
        )
        return bool(enabled.value) if ok else True
    except Exception:
        return True


def _hex_to_colorref(hex_color: str) -> int:
    r, g, b = hex_to_rgb(hex_color)
    return (b << 16) | (g << 8) | r


def apply_window_dwm_theme(window: tk.Wm, palette: ThemePalette) -> None:
    """Sync Windows 11/10 DWM title bar dark mode, caption, text, and border colors."""
    if sys.platform != "win32":
        return
    try:
        user32 = ctypes.windll.user32
        dwmapi = ctypes.windll.dwmapi
        wid = window.winfo_id()
        hwnd = user32.GetParent(wid) or wid
        if not hwnd:
            return

        dark_val = ctypes.c_int(1 if palette.mode == "dark" else 0)
        # DWMWA_USE_IMMERSIVE_DARK_MODE (20 on Win10 20H1+/Win11, fallback 19)
        res = dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd), 20, ctypes.byref(dark_val), ctypes.sizeof(dark_val)
        )
        if res != 0:
            dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(hwnd), 19, ctypes.byref(dark_val), ctypes.sizeof(dark_val)
            )

        # Windows 11 title bar colors: Border=34, Caption=35, Text=36
        caption_color = ctypes.c_uint32(_hex_to_colorref(palette.bg_mica))
        text_color = ctypes.c_uint32(_hex_to_colorref(palette.text_primary))
        border_color = ctypes.c_uint32(_hex_to_colorref(palette.bg_content_border))
        dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd), 35, ctypes.byref(caption_color), ctypes.sizeof(caption_color)
        )
        dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd), 36, ctypes.byref(text_color), ctypes.sizeof(text_color)
        )
        dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd), 34, ctypes.byref(border_color), ctypes.sizeof(border_color)
        )
    except Exception:
        pass


def get_asset_path(filename: str) -> Path:
    """Resolve asset path both in source checkout and PyInstaller onefile bundle."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS")) / "assets" / filename
    return Path(__file__).resolve().parent.parent / "assets" / filename


def set_windows_app_id(app_id: str = "MinhMPT.TrueStretchedNVIDIA.App") -> None:
    """Set explicit Windows AppUserModelID so Taskbar shows the app's own icon."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception:
        pass


def apply_window_icon(window: tk.Wm, apply_default: bool = True) -> None:
    """Apply the unified app icon (.ico + 64px PNG iconphoto) safely to a Tk window."""
    try:
        ico_path = get_asset_path("app_icon.ico")
        if ico_path.exists():
            if apply_default:
                window.iconbitmap(default=str(ico_path))
            else:
                window.iconbitmap(str(ico_path))
    except Exception:
        pass
    try:
        png_path = get_asset_path("app_icon_64.png")
        if png_path.exists():
            photo = tk.PhotoImage(file=str(png_path), master=window)  # type: ignore[arg-type]
            setattr(window, "_app_icon_photo", photo)
            window.iconphoto(apply_default, photo)
    except Exception:
        pass
