from __future__ import annotations

from pathlib import Path
from typing import Tuple

from PIL import Image, ImageDraw, ImageFilter


CANVAS_SIZE = 1024
OUT_DIR = Path(__file__).resolve().parent.parent / "assets"


def _lerp_rgba(
    c1: Tuple[int, int, int, int], c2: Tuple[int, int, int, int], t: float
) -> Tuple[int, int, int, int]:
    t = max(0.0, min(1.0, t))
    return tuple(int(round(a + (b - a) * t)) for a, b in zip(c1, c2))  # type: ignore[return-value]


def _make_vertical_gradient(
    width: int,
    height: int,
    top_rgba: Tuple[int, int, int, int],
    bot_rgba: Tuple[int, int, int, int],
) -> Image.Image:
    col = Image.new("RGBA", (1, height))
    px = col.load()
    denom = max(1, height - 1)
    for y in range(height):
        px[0, y] = _lerp_rgba(top_rgba, bot_rgba, y / denom)
    return col.resize((width, height), Image.Resampling.BILINEAR)


def _make_horizontal_gradient(
    width: int,
    height: int,
    left_rgba: Tuple[int, int, int, int],
    right_rgba: Tuple[int, int, int, int],
) -> Image.Image:
    row = Image.new("RGBA", (width, 1))
    px = row.load()
    denom = max(1, width - 1)
    for x in range(width):
        px[x, 0] = _lerp_rgba(left_rgba, right_rgba, x / denom)
    return row.resize((width, height), Image.Resampling.BILINEAR)


def _draw_dashed_rect(
    draw: ImageDraw.ImageDraw,
    box: Tuple[int, int, int, int],
    color: Tuple[int, int, int, int],
    width: int = 8,
    dash: int = 28,
    gap: int = 20,
) -> None:
    x0, y0, x1, y1 = box
    # Top & bottom edges
    x = x0
    while x < x1:
        end_x = min(x1, x + dash)
        draw.line([(x, y0), (end_x, y0)], fill=color, width=width)
        draw.line([(x, y1), (end_x, y1)], fill=color, width=width)
        x += dash + gap
    # Left & right edges
    y = y0
    while y < y1:
        end_y = min(y1, y + dash)
        draw.line([(x0, y), (x0, end_y)], fill=color, width=width)
        draw.line([(x1, y), (x1, end_y)], fill=color, width=width)
        y += dash + gap


def build_master_icon() -> Image.Image:
    s = CANVAS_SIZE
    base = Image.new("RGBA", (s, s), (0, 0, 0, 0))

    # 1. Soft drop shadow beneath the Fluent app tile
    tile_box = (64, 64, 960, 960)
    tile_r = 210
    shadow_mask = Image.new("L", (s, s), 0)
    sm_draw = ImageDraw.Draw(shadow_mask)
    sm_draw.rounded_rectangle((64, 86, 960, 978), radius=tile_r, fill=120)
    shadow_mask = shadow_mask.filter(ImageFilter.GaussianBlur(26))
    shadow_layer = Image.new("RGBA", (s, s), (0, 0, 0, 255))
    shadow_layer.putalpha(shadow_mask)
    base.alpha_composite(shadow_layer)

    # 2. Rounded Windows 11 Fluent tile with vertical dark blue-slate gradient
    tw, th = tile_box[2] - tile_box[0], tile_box[3] - tile_box[1]
    tile_grad = _make_vertical_gradient(tw, th, (30, 42, 58, 255), (14, 21, 32, 255))

    # Subtle ambient radial glow in upper-middle behind the screen
    glow = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((tw // 2 - 360, th // 2 - 360, tw // 2 + 360, th // 2 + 240), fill=(56, 189, 248, 42))
    gd.ellipse((tw // 2 - 100, th // 2 - 220, tw // 2 + 430, th // 2 + 240), fill=(74, 222, 128, 30))
    glow = glow.filter(ImageFilter.GaussianBlur(90))
    tile_grad.alpha_composite(glow)

    tile_mask = Image.new("L", (tw, th), 0)
    ImageDraw.Draw(tile_mask).rounded_rectangle((0, 0, tw - 1, th - 1), radius=tile_r, fill=255)
    tile_img = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    tile_img.paste(tile_grad, (0, 0), mask=tile_mask)
    base.alpha_composite(tile_img, dest=(tile_box[0], tile_box[1]))

    # Thin outer tile highlight border (subtle glass edge)
    border_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    bd = ImageDraw.Draw(border_layer)
    bd.rounded_rectangle(tile_box, radius=tile_r, outline=(96, 205, 255, 78), width=8)
    bd.rounded_rectangle((72, 72, 952, 952), radius=tile_r - 8, outline=(255, 255, 255, 36), width=3)
    base.alpha_composite(border_layer)

    # 3. Monitor stand (neck + sleek rounded base)
    stand_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    sd = ImageDraw.Draw(stand_layer)
    sd.rounded_rectangle((464, 682, 560, 772), radius=14, fill=(100, 116, 139, 255))
    sd.rounded_rectangle((334, 756, 690, 798), radius=21, fill=(148, 163, 184, 255))
    sd.rounded_rectangle((334, 756, 690, 776), radius=12, fill=(203, 213, 225, 110))
    base.alpha_composite(stand_layer)

    # 4. Widescreen monitor bezel & inner screen
    mon_box = (150, 245, 874, 695)
    mon_r = 46
    mon_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    md = ImageDraw.Draw(mon_layer)
    # Soft cyan-emerald back halo behind monitor
    mon_glow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    mgd = ImageDraw.Draw(mon_glow)
    mgd.rounded_rectangle((140, 240, 884, 700), radius=54, fill=(56, 189, 248, 60))
    mon_glow = mon_glow.filter(ImageFilter.GaussianBlur(28))
    base.alpha_composite(mon_glow)

    # Outer monitor body & crisp border
    md.rounded_rectangle(mon_box, radius=mon_r, fill=(39, 53, 73, 255), outline=(96, 205, 255, 220), width=12)

    # Inner screen with subtle gradient
    scr_box = (182, 277, 842, 663)
    scr_r = 26
    sw, sh = scr_box[2] - scr_box[0], scr_box[3] - scr_box[1]
    scr_grad = _make_vertical_gradient(sw, sh, (19, 29, 43, 255), (12, 19, 30, 255))
    scr_mask = Image.new("L", (sw, sh), 0)
    ImageDraw.Draw(scr_mask).rounded_rectangle((0, 0, sw - 1, sh - 1), radius=scr_r, fill=255)
    scr_img = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    scr_img.paste(scr_grad, (0, 0), mask=scr_mask)

    mon_layer.alpha_composite(scr_img, dest=(scr_box[0], scr_box[1]))
    base.alpha_composite(mon_layer)

    # 5. Inside screen: subtle 4:3 dashed reference frame + stretched chevrons + center crosshair
    art = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ad = ImageDraw.Draw(art)

    # Subtle 4:3 box (width ~ 4:3 of inner height 386 => ~514 -> inset slightly for clarity)
    ref_box = (318, 305, 706, 635)
    _draw_dashed_rect(ad, ref_box, color=(226, 232, 240, 120), width=9, dash=30, gap=22)

    # Stretched gradient bar behind arrows connecting left <-> right
    bar_w = 576
    bar_h = 26
    bar_grad = _make_horizontal_gradient(bar_w, bar_h, (96, 205, 255, 235), (74, 222, 128, 235))
    bar_mask = Image.new("L", (bar_w, bar_h), 0)
    ImageDraw.Draw(bar_mask).rounded_rectangle((0, 0, bar_w - 1, bar_h - 1), radius=bar_h // 2, fill=255)
    bar_img = Image.new("RGBA", (bar_w, bar_h), (0, 0, 0, 0))
    bar_img.paste(bar_grad, (0, 0), mask=bar_mask)
    art.alpha_composite(bar_img, dest=(224, 470 - bar_h // 2))

    # Left bold chevron / arrow pointing left (Fluent Cyan #60CDFF)
    left_cyan = (96, 205, 255, 255)
    ad.polygon(
        [(208, 470), (318, 376), (318, 564)],
        fill=left_cyan,
    )
    # Right bold chevron / arrow pointing right (Emerald #4ADE80)
    right_emerald = (74, 222, 128, 255)
    ad.polygon(
        [(816, 470), (706, 376), (706, 564)],
        fill=right_emerald,
    )

    # Crisp edge stretch ticks on inner left & right screen borders
    ad.rounded_rectangle((196, 326, 210, 614), radius=7, fill=(96, 205, 255, 190))
    ad.rounded_rectangle((814, 326, 828, 614), radius=7, fill=(74, 222, 128, 190))

    # Crisp center FPS crosshair dot
    cx, cy = 512, 470
    ad.ellipse((cx - 32, cy - 32, cx + 32, cy + 32), fill=(15, 23, 35, 255), outline=(255, 255, 255, 240), width=7)
    ad.ellipse((cx - 10, cy - 10, cx + 10, cy + 10), fill=(255, 255, 255, 255))

    base.alpha_composite(art)
    return base


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    master = build_master_icon()

    png_256 = master.resize((256, 256), Image.Resampling.LANCZOS)
    png_64 = master.resize((64, 64), Image.Resampling.LANCZOS)
    png_24 = master.resize((24, 24), Image.Resampling.LANCZOS)

    png_256.save(OUT_DIR / "app_icon.png", format="PNG")
    png_64.save(OUT_DIR / "app_icon_64.png", format="PNG")
    png_24.save(OUT_DIR / "app_icon_24.png", format="PNG")

    ico_sizes = [16, 24, 32, 48, 64, 128, 256]
    resized_frames = [master.resize((sz, sz), Image.Resampling.LANCZOS) for sz in ico_sizes]
    # Save largest as primary with crisp pre-downsampled smaller frames appended
    resized_frames[-1].save(
        OUT_DIR / "app_icon.ico",
        format="ICO",
        sizes=[(sz, sz) for sz in ico_sizes],
        append_images=resized_frames[:-1],
    )
    print(f"Generated icons in {OUT_DIR}")


if __name__ == "__main__":
    main()
