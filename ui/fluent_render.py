from __future__ import annotations

import math
import struct
import tkinter as tk
import weakref
import zlib
from collections import OrderedDict
from typing import Optional, Tuple

try:
    from PIL import Image, ImageDraw, ImageTk

    _HAS_PIL = True
except Exception:
    _HAS_PIL = False

_MAX_CACHE_PER_ROOT = 320
_ROOT_CACHES: "weakref.WeakKeyDictionary[tk.Misc, OrderedDict]" = weakref.WeakKeyDictionary()


def _hex_to_rgba(color: str, alpha: int = 255) -> Tuple[int, int, int, int]:
    if not color:
        return (0, 0, 0, 0)
    c = color.strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        return (0, 0, 0, 0)
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), alpha)


def _blend_rgba(
    dst: Tuple[int, int, int, int], src: Tuple[int, int, int, int], cov: float
) -> Tuple[int, int, int, int]:
    a = max(0.0, min(1.0, cov)) * (src[3] / 255.0)
    if a <= 0.0:
        return dst
    if a >= 1.0:
        return (src[0], src[1], src[2], 255)
    inv = 1.0 - a
    da = dst[3] / 255.0
    out_a = a + da * inv
    if out_a <= 0.0:
        return (0, 0, 0, 0)
    r = (src[0] * a + dst[0] * da * inv) / out_a
    g = (src[1] * a + dst[1] * da * inv) / out_a
    b = (src[2] * a + dst[2] * da * inv) / out_a
    return (int(round(r)), int(round(g)), int(round(b)), int(round(out_a * 255)))


def _encode_png_rgba(width: int, height: int, pixels: bytearray) -> bytes:
    """Encode raw RGBA bytearray into PNG bytes using pure Python stdlib."""
    stride = width * 4
    raw = bytearray()
    for y in range(height):
        raw.append(0)  # Filter type 0 (None)
        start = y * stride
        raw.extend(pixels[start : start + stride])

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=6)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def _get_cache(master: Optional[tk.Misc]) -> Tuple[Optional[tk.Misc], Optional[OrderedDict]]:
    root = None
    if master is not None:
        try:
            root = master.winfo_toplevel()
        except Exception:
            root = master
    else:
        root = tk._default_root  # type: ignore[attr-defined]
    if root is None:
        return None, None
    try:
        cache = _ROOT_CACHES.get(root)
        if cache is None:
            cache = OrderedDict()
            _ROOT_CACHES[root] = cache
        return root, cache
    except TypeError:
        return root, None


def clear_cache(master: Optional[tk.Misc] = None) -> None:
    if master is None:
        _ROOT_CACHES.clear()
        return
    try:
        root = master.winfo_toplevel()
        _ROOT_CACHES.pop(root, None)
    except Exception:
        pass


def _render_rounded_rect_pil(
    width: int,
    height: int,
    radius: float,
    fill: str,
    border: str,
    bg: str,
    border_width: float,
    master: Optional[tk.Misc],
):
    scale = 4
    sw, sh = max(1, width * scale), max(1, height * scale)
    sr = max(0, min(radius * scale, min(sw, sh) / 2.0))
    bg_rgba = _hex_to_rgba(bg, 255) if bg else (0, 0, 0, 0)
    img = Image.new("RGBA", (sw, sh), bg_rgba)
    draw = ImageDraw.Draw(img)
    fill_rgba = _hex_to_rgba(fill, 255)
    bw = max(0, border_width * scale) if border else 0

    if border and bw > 0:
        border_rgba = _hex_to_rgba(border, 255)
        draw.rounded_rectangle([0, 0, sw - 1, sh - 1], radius=sr, fill=fill_rgba, outline=border_rgba, width=max(1, int(round(bw))))
    else:
        draw.rounded_rectangle([0, 0, sw - 1, sh - 1], radius=sr, fill=fill_rgba)

    out = img.resize((width, height), Image.Resampling.LANCZOS)
    return ImageTk.PhotoImage(out, master=master)


def _rasterize_rounded_rect_pixels(
    width: int,
    height: int,
    radius: float,
    fill: str,
    border: str,
    bg: str,
    border_width: float,
) -> bytearray:
    r = max(0.0, min(float(radius), min(width, height) / 2.0))
    bg_rgba = _hex_to_rgba(bg, 255) if bg else (0, 0, 0, 0)
    fill_rgba = _hex_to_rgba(fill, 255)
    border_rgba = _hex_to_rgba(border, 255) if border and border_width > 0 else (0, 0, 0, 0)
    bw = float(border_width) if border and border_width > 0 else 0.0

    hw = width / 2.0
    hh = height / 2.0
    bx = max(0.0, hw - r)
    by = max(0.0, hh - r)
    pixels = bytearray(width * height * 4)

    idx = 0
    for y in range(height):
        dy = abs((y + 0.5) - hh) - by
        dy_pos = dy if dy > 0.0 else 0.0
        for x in range(width):
            dx = abs((x + 0.5) - hw) - bx
            dx_pos = dx if dx > 0.0 else 0.0
            outside = math.hypot(dx_pos, dy_pos)
            inside = max(dx, dy)
            sdf = outside + (inside if inside < 0.0 else 0.0) - r

            outer_cov = max(0.0, min(1.0, 0.5 - sdf))
            px = bg_rgba
            if outer_cov > 0.0:
                if bw > 0.0:
                    inner_cov = max(0.0, min(1.0, 0.5 - (sdf + bw)))
                    # First paint border over bg, then fill inside
                    px = _blend_rgba(px, border_rgba, outer_cov)
                    if inner_cov > 0.0:
                        px = _blend_rgba(px, fill_rgba, inner_cov)
                else:
                    px = _blend_rgba(px, fill_rgba, outer_cov)

            pixels[idx] = px[0]
            pixels[idx + 1] = px[1]
            pixels[idx + 2] = px[2]
            pixels[idx + 3] = px[3]
            idx += 4

    return pixels


def _render_rounded_rect_stdlib(
    width: int,
    height: int,
    radius: float,
    fill: str,
    border: str,
    bg: str,
    border_width: float,
    master: Optional[tk.Misc],
) -> tk.PhotoImage:
    pixels = _rasterize_rounded_rect_pixels(width, height, radius, fill, border, bg, border_width)
    png_bytes = _encode_png_rgba(width, height, pixels)
    return tk.PhotoImage(data=png_bytes, format="png", master=master)


def _render_rounded_corners_pil(
    radius: float,
    fill: str,
    border: str,
    bg: str,
    border_width: float,
    master: Optional[tk.Misc],
):
    c = max(2, int(round(radius)) + 1)
    size = 2 * c + 2
    scale = 4
    ss = size * scale
    sr = max(0.0, min(radius * scale, ss / 2.0))
    bg_rgba = _hex_to_rgba(bg, 255) if bg else (0, 0, 0, 0)
    fill_rgba = _hex_to_rgba(fill, 255)
    bw = max(0.0, border_width * scale) if border else 0.0

    img = Image.new("RGBA", (ss, ss), bg_rgba)
    draw = ImageDraw.Draw(img)
    if border and bw > 0:
        border_rgba = _hex_to_rgba(border, 255)
        draw.rounded_rectangle(
            [0, 0, ss - 1, ss - 1],
            radius=sr,
            fill=fill_rgba,
            outline=border_rgba,
            width=max(1, int(round(bw))),
        )
    else:
        draw.rounded_rectangle([0, 0, ss - 1, ss - 1], radius=sr, fill=fill_rgba)

    small = img.resize((size, size), Image.Resampling.LANCZOS)
    nw = ImageTk.PhotoImage(small.crop((0, 0, c, c)), master=master)
    ne = ImageTk.PhotoImage(small.crop((size - c, 0, size, c)), master=master)
    sw = ImageTk.PhotoImage(small.crop((0, size - c, c, size)), master=master)
    se = ImageTk.PhotoImage(small.crop((size - c, size - c, size, size)), master=master)
    return (c, nw, ne, sw, se)


def _crop_rgba_bytes(pixels: bytearray, full_w: int, x0: int, y0: int, crop_w: int, crop_h: int) -> bytearray:
    out = bytearray(crop_w * crop_h * 4)
    src_stride = full_w * 4
    dst_stride = crop_w * 4
    for row in range(crop_h):
        src_start = (y0 + row) * src_stride + x0 * 4
        dst_start = row * dst_stride
        out[dst_start : dst_start + dst_stride] = pixels[src_start : src_start + dst_stride]
    return out


def _render_rounded_corners_stdlib(
    radius: float,
    fill: str,
    border: str,
    bg: str,
    border_width: float,
    master: Optional[tk.Misc],
):
    c = max(2, int(round(radius)) + 1)
    size = 2 * c + 2
    pixels = _rasterize_rounded_rect_pixels(size, size, radius, fill, border, bg, border_width)
    boxes = (
        (0, 0),
        (size - c, 0),
        (0, size - c),
        (size - c, size - c),
    )
    corners = []
    for x0, y0 in boxes:
        sub = _crop_rgba_bytes(pixels, size, x0, y0, c, c)
        corners.append(tk.PhotoImage(data=_encode_png_rgba(c, c, sub), format="png", master=master))
    return (c, corners[0], corners[1], corners[2], corners[3])


def render_rounded_corners(
    radius: float,
    fill: str,
    border: str = "",
    bg: str = "",
    border_width: float = 1.0,
    master: Optional[tk.Misc] = None,
):
    """Render and cache 4 tiny anti-aliased corner PhotoImages for 9-slice cards."""
    r = max(0.0, float(radius))
    bw = max(0.0, float(border_width))
    root, cache = _get_cache(master)
    key = ("rcorners", round(r, 2), fill, border, bg, round(bw, 2), _HAS_PIL)

    if cache is not None and key in cache:
        cache.move_to_end(key)
        return cache[key]

    if _HAS_PIL:
        try:
            result = _render_rounded_corners_pil(r, fill, border, bg, bw, master=root)
        except Exception:
            result = _render_rounded_corners_stdlib(r, fill, border, bg, bw, master=root)
    else:
        result = _render_rounded_corners_stdlib(r, fill, border, bg, bw, master=root)

    if cache is not None:
        cache[key] = result
        while len(cache) > _MAX_CACHE_PER_ROOT:
            cache.popitem(last=False)
    return result


def _render_circle_pil(
    diameter: int,
    fill: str,
    border: str,
    bg: str,
    border_width: float,
    master: Optional[tk.Misc],
):
    scale = 4
    sd = max(1, diameter * scale)
    bg_rgba = _hex_to_rgba(bg, 255) if bg else (0, 0, 0, 0)
    img = Image.new("RGBA", (sd, sd), bg_rgba)
    draw = ImageDraw.Draw(img)
    fill_rgba = _hex_to_rgba(fill, 255)
    bw = max(0, border_width * scale) if border else 0

    if border and bw > 0:
        border_rgba = _hex_to_rgba(border, 255)
        draw.ellipse([0, 0, sd - 1, sd - 1], fill=fill_rgba, outline=border_rgba, width=max(1, int(round(bw))))
    else:
        draw.ellipse([0, 0, sd - 1, sd - 1], fill=fill_rgba)

    out = img.resize((diameter, diameter), Image.Resampling.LANCZOS)
    return ImageTk.PhotoImage(out, master=master)


def _render_circle_stdlib(
    diameter: int,
    fill: str,
    border: str,
    bg: str,
    border_width: float,
    master: Optional[tk.Misc],
) -> tk.PhotoImage:
    return _render_rounded_rect_stdlib(
        diameter, diameter, diameter / 2.0, fill, border, bg, border_width, master
    )


def render_rounded_rect(
    width: int,
    height: int,
    radius: float,
    fill: str,
    border: str = "",
    bg: str = "",
    border_width: float = 1.0,
    master: Optional[tk.Misc] = None,
):
    """Render an anti-aliased rounded rectangle as a Tk PhotoImage (LRU cached)."""
    w = max(2, int(round(width)))
    h = max(2, int(round(height)))
    r = max(0.0, min(float(radius), min(w, h) / 2.0))
    bw = max(0.0, float(border_width))
    root, cache = _get_cache(master)
    key = ("rrect", w, h, round(r, 2), fill, border, bg, round(bw, 2), _HAS_PIL)

    if cache is not None and key in cache:
        cache.move_to_end(key)
        return cache[key]

    if _HAS_PIL:
        try:
            img = _render_rounded_rect_pil(w, h, r, fill, border, bg, bw, master=root)
        except Exception:
            img = _render_rounded_rect_stdlib(w, h, r, fill, border, bg, bw, master=root)
    else:
        img = _render_rounded_rect_stdlib(w, h, r, fill, border, bg, bw, master=root)

    if cache is not None:
        cache[key] = img
        while len(cache) > _MAX_CACHE_PER_ROOT:
            cache.popitem(last=False)
    return img


def render_pill(
    width: int,
    height: int,
    fill: str,
    border: str = "",
    bg: str = "",
    border_width: float = 1.0,
    master: Optional[tk.Misc] = None,
):
    return render_rounded_rect(
        width=width,
        height=height,
        radius=min(width, height) / 2.0,
        fill=fill,
        border=border,
        bg=bg,
        border_width=border_width,
        master=master,
    )


def render_circle(
    diameter: int,
    fill: str,
    border: str = "",
    bg: str = "",
    border_width: float = 1.0,
    master: Optional[tk.Misc] = None,
):
    d = max(2, int(round(diameter)))
    bw = max(0.0, float(border_width))
    root, cache = _get_cache(master)
    key = ("circle", d, fill, border, bg, round(bw, 2), _HAS_PIL)

    if cache is not None and key in cache:
        cache.move_to_end(key)
        return cache[key]

    if _HAS_PIL:
        try:
            img = _render_circle_pil(d, fill, border, bg, bw, master=root)
        except Exception:
            img = _render_circle_stdlib(d, fill, border, bg, bw, master=root)
    else:
        img = _render_circle_stdlib(d, fill, border, bg, bw, master=root)

    if cache is not None:
        cache[key] = img
        while len(cache) > _MAX_CACHE_PER_ROOT:
            cache.popitem(last=False)
    return img
