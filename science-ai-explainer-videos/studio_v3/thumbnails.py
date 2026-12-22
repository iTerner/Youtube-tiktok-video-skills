"""3-layer atmospheric YouTube Long (16:9) thumbnail and Shorts/TikTok (9:16, 3:4-safe) cover composer."""

from __future__ import annotations

import argparse
import math
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

FONT_CANDIDATES = (
    Path(r"C:\Windows\Fonts\segoeuib.ttf"),
    Path(r"C:\Windows\Fonts\arialbd.ttf"),
    Path(r"C:\Windows\Fonts\georgiab.ttf"),
    Path(r"C:\Windows\Fonts\calibrib.ttf"),
)

IMAGE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".bmp"})
GOLD_ACCENT_RGBA = (255, 209, 102, 255)
WHITE_RGBA = (255, 255, 255, 255)
OBSIDIAN_STROKE_RGBA = (5, 8, 20, 245)


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(c * 2 for c in cleaned)
    if len(cleaned) != 6:
        raise ValueError(f"Invalid hex color: {hex_color!r}")
    return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in FONT_CANDIDATES:
        if candidate.is_file():
            try:
                return ImageFont.truetype(str(candidate), size)
            except OSError:
                continue
    return ImageFont.load_default()


def extract_hero_frame(source: Path, timestamp_s: float | None = None) -> Image.Image:
    """Load a hero image directly or extract a frame from an MP4 via ffmpeg."""
    source = Path(source)
    if source.suffix.lower() in IMAGE_EXTS:
        return Image.open(source).convert("RGBA")
    if timestamp_s is None:
        probe = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "csv=p=0",
                str(source),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        dur = float(probe.stdout.strip() or "10.0")
        timestamp_s = max(0.5, dur * 0.65)
    with tempfile.TemporaryDirectory() as tmp:
        out_png = Path(tmp) / "hero_frame.png"
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-ss",
                f"{timestamp_s:.3f}",
                "-i",
                str(source),
                "-frames:v",
                "1",
                str(out_png),
            ],
            check=True,
        )
        return Image.open(out_png).convert("RGBA")


def _fit_cover(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    sw, sh = img.size
    scale = max(target_w / max(sw, 1), target_h / max(sh, 1))
    nw, nh = max(1, int(round(sw * scale))), max(1, int(round(sh * scale)))
    resized = img.resize((nw, nh), Image.Resampling.LANCZOS)
    x0 = (nw - target_w) // 2
    y0 = (nh - target_h) // 2
    return resized.crop((x0, y0, x0 + target_w, y0 + target_h))


def _fit_contain(img: Image.Image, max_w: int, max_h: int) -> Image.Image:
    sw, sh = img.size
    scale = min(max_w / max(sw, 1), max_h / max(sh, 1))
    nw, nh = max(1, int(round(sw * scale))), max(1, int(round(sh * scale)))
    return img.resize((nw, nh), Image.Resampling.LANCZOS)


def generate_atmospheric_bg(
    width: int,
    height: int,
    accent_hex: str = "#4CC9F0",
    secondary_hex: str = "#B388FF",
    seed: int = 0,
) -> Image.Image:
    """Generate a rich, non-flat-black volumetric obsidian-nebula background.

    Layers:
      1. Deep radial obsidian-cosmos gradient (#08142E -> #122B5C -> #050918).
      2. Anisotropic volumetric nebula clouds tinted with accent_hex & secondary_hex.
      3. Subtle blurred depth-of-field perspective/coordinate grid.
      4. Soft deterministic bokeh light specks.
      5. Directional rim glow so thumbnails pop on dark-mode and light-mode feeds.
    """
    rng = np.random.default_rng(seed)
    accent = np.array(_hex_to_rgb(accent_hex), dtype=np.float32)
    secondary = np.array(_hex_to_rgb(secondary_hex), dtype=np.float32)

    # Normalized coordinate grid in [-1, 1]
    xs = np.linspace(-1.0, 1.0, width, dtype=np.float32)
    ys = np.linspace(-1.0, 1.0, height, dtype=np.float32)
    xx, yy = np.meshgrid(xs, ys)

    # 1. Deep volumetric cosmos-obsidian base gradient (never flat black)
    r2 = (xx * 0.85) ** 2 + ((yy + 0.08) * 0.95) ** 2
    core_falloff = np.exp(-r2 * 1.15)
    outer_floor = np.array([8.0, 18.0, 40.0], dtype=np.float32)   # #081228 deep midnight navy
    inner_glow = np.array([20.0, 46.0, 96.0], dtype=np.float32)   # #142E60 volumetric royal indigo
    canvas = outer_floor[None, None, :] + core_falloff[:, :, None] * (inner_glow - outer_floor)[None, None, :]

    # 2. Smooth radial nebula clouds (deterministic jitter via seed)
    cloud_specs = [
        (-0.38 + float(rng.uniform(-0.10, 0.10)), -0.18 + float(rng.uniform(-0.08, 0.08)), 0.72, 0.55, accent, 0.34),
        (0.42 + float(rng.uniform(-0.10, 0.10)), 0.24 + float(rng.uniform(-0.08, 0.08)), 0.78, 0.62, secondary, 0.30),
        (0.05 + float(rng.uniform(-0.12, 0.12)), -0.05 + float(rng.uniform(-0.12, 0.12)), 0.52, 0.48, 0.55 * accent + 0.45 * secondary, 0.20),
        (-0.55 + float(rng.uniform(-0.08, 0.08)), 0.58 + float(rng.uniform(-0.08, 0.08)), 0.65, 0.50, secondary, 0.18),
    ]
    for cx, cy, sx, sy, color, strength in cloud_specs:
        d2 = ((xx - cx) / sx) ** 2 + ((yy - cy) / sy) ** 2
        blob = np.exp(-d2 * 1.8) * strength
        canvas += blob[:, :, None] * color[None, None, :]

    # Subtle directional rim glow along top and bottom-right edges for feed separation
    top_rim = np.exp(-((yy + 1.0) / 0.24) ** 2) * np.exp(-(xx / 0.85) ** 2) * 0.22
    bottom_rim = np.exp(-((yy - 1.0) / 0.26) ** 2) * np.exp(-((xx - 0.25) / 0.90) ** 2) * 0.16
    canvas += top_rim[:, :, None] * accent[None, None, :]
    canvas += bottom_rim[:, :, None] * secondary[None, None, :]

    # Subtle atmospheric micro-grain so gradients never band in 8-bit PNG
    grain = rng.normal(0.0, 1.3, size=(height, width, 1)).astype(np.float32)
    canvas = np.clip(canvas + grain, 0.0, 255.0).astype(np.uint8)
    base_rgba = Image.fromarray(canvas, mode="RGB").convert("RGBA")

    # 3. Subtle blurred depth-of-field coordinate / perspective grid
    grid_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(grid_layer)
    accent_rgb = tuple(int(c) for c in accent)
    secondary_rgb = tuple(int(c) for c in secondary)

    # Coordinate grid in upper/mid space
    step = max(56, min(width, height) // 11)
    cx_px, cy_px = width // 2, int(height * 0.56)
    for x in range(cx_px % step, width, step):
        gdraw.line([(x, 0), (x, height)], fill=(*accent_rgb, 26), width=1)
    for y in range(cy_px % step, height, step):
        gdraw.line([(0, y), (width, y)], fill=(*accent_rgb, 24), width=1)

    # Perspective floor lines radiating from horizon for subtle 3D depth
    horizon_y = int(height * 0.58)
    vanish_x = int(width * 0.5)
    for i in range(-8, 9):
        bottom_x = vanish_x + int(i * width * 0.14)
        gdraw.line([(vanish_x, horizon_y), (bottom_x, height)], fill=(*secondary_rgb, 28), width=2)
    for k in range(1, 7):
        t = (k / 6.0) ** 1.7
        y_line = int(horizon_y + t * (height - horizon_y))
        gdraw.line([(0, y_line), (width, y_line)], fill=(*secondary_rgb, 22), width=1)

    grid_layer = grid_layer.filter(ImageFilter.GaussianBlur(radius=max(1.5, min(width, height) / 480.0)))

    # Softly fade grid toward edges so it feels like shallow depth-of-field optics
    grid_arr = np.array(grid_layer, dtype=np.float32)
    dof_mask = np.clip(np.exp(-((xx * 0.85) ** 2 + ((yy - 0.12) * 0.95) ** 2) * 1.15), 0.18, 1.0)
    grid_arr[:, :, 3] *= dof_mask
    grid_layer = Image.fromarray(np.clip(grid_arr, 0, 255).astype(np.uint8), mode="RGBA")
    base_rgba = Image.alpha_composite(base_rgba, grid_layer)

    # 4. Soft bokeh light specks (crisp stars + larger out-of-focus orbs)
    bokeh_far = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    bdraw_far = ImageDraw.Draw(bokeh_far)
    bokeh_near = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    bdraw_near = ImageDraw.Draw(bokeh_near)

    palette_choices = [accent_rgb, secondary_rgb, (230, 236, 245), (255, 209, 102)]
    scale_ref = min(width, height)

    # Soft large bokeh orbs
    for _ in range(16):
        bx = int(rng.uniform(0.04 * width, 0.96 * width))
        by = int(rng.uniform(0.04 * height, 0.96 * height))
        rad = int(rng.uniform(scale_ref * 0.012, scale_ref * 0.042))
        col = palette_choices[int(rng.integers(0, len(palette_choices)))]
        alpha = int(rng.integers(22, 56))
        bdraw_far.ellipse([bx - rad, by - rad, bx + rad, by + rad], fill=(*col, alpha))

    # Crisp pin-point cosmic specks
    for _ in range(28):
        bx = int(rng.uniform(0.02 * width, 0.98 * width))
        by = int(rng.uniform(0.02 * height, 0.98 * height))
        rad = max(2, int(rng.uniform(2, max(3, scale_ref * 0.005))))
        col = palette_choices[int(rng.integers(0, len(palette_choices)))]
        alpha = int(rng.integers(75, 165))
        bdraw_near.ellipse([bx - rad, by - rad, bx + rad, by + rad], fill=(*col, alpha))

    bokeh_far = bokeh_far.filter(ImageFilter.GaussianBlur(radius=max(8, scale_ref // 55)))
    bokeh_near = bokeh_near.filter(ImageFilter.GaussianBlur(radius=1.2))
    base_rgba = Image.alpha_composite(base_rgba, bokeh_far)
    base_rgba = Image.alpha_composite(base_rgba, bokeh_near)

    # 5. Subtle outer frame rim sheen for light/dark feed contrast
    rim_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    rdraw = ImageDraw.Draw(rim_layer)
    rdraw.rectangle([0, 0, width - 1, height - 1], outline=(*accent_rgb, 65), width=max(3, scale_ref // 240))
    rim_layer = rim_layer.filter(ImageFilter.GaussianBlur(radius=4))
    base_rgba = Image.alpha_composite(base_rgba, rim_layer)

    return base_rgba.convert("RGB")


def _hero_has_transparency(hero: Image.Image) -> bool:
    alpha = np.array(hero.getchannel("A"), dtype=np.uint8)
    # Consider transparent if at least 5% of pixels have alpha < 245
    return float(np.mean(alpha < 245)) >= 0.05


def _composite_hero(
    bg: Image.Image,
    hero: Image.Image,
    *,
    accent_hex: str,
    box_center_y: int,
    max_w: int,
    max_h: int,
) -> Image.Image:
    """Composite a transparent Manim hero (with optical bloom) or opaque video frame over bg."""
    canvas = bg.convert("RGBA")
    cw, ch = canvas.size
    accent_rgb = _hex_to_rgb(accent_hex)

    if _hero_has_transparency(hero):
        fitted = _fit_contain(hero, max_w, max_h)
        fw, fh = fitted.size
        x0 = (cw - fw) // 2
        y0 = max(0, min(ch - fh, box_center_y - fh // 2))

        hero_layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        hero_layer.paste(fitted, (x0, y0), fitted)

        # Soft outer optical bloom: combine hero colors + accent-tinted alpha halo
        alpha_mask = hero_layer.getchannel("A")
        accent_halo = Image.new("RGBA", (cw, ch), (*accent_rgb, 0))
        accent_halo.putalpha(alpha_mask)
        bloom_wide = accent_halo.filter(ImageFilter.GaussianBlur(radius=max(18, min(cw, ch) // 28)))
        # Attenuate wide halo alpha for clean atmospheric glow
        bw_arr = np.array(bloom_wide, dtype=np.float32)
        bw_arr[:, :, 3] = np.clip(bw_arr[:, :, 3] * 0.55, 0, 255)
        bloom_wide = Image.fromarray(bw_arr.astype(np.uint8), mode="RGBA")

        bloom_tight = hero_layer.filter(ImageFilter.GaussianBlur(radius=max(6, min(cw, ch) // 90)))
        bt_arr = np.array(bloom_tight, dtype=np.float32)
        bt_arr[:, :, 3] = np.clip(bt_arr[:, :, 3] * 0.72, 0, 255)
        bloom_tight = Image.fromarray(bt_arr.astype(np.uint8), mode="RGBA")

        canvas = Image.alpha_composite(canvas, bloom_wide)
        canvas = Image.alpha_composite(canvas, bloom_tight)
        canvas = Image.alpha_composite(canvas, hero_layer)
        return canvas

    # Opaque frame fallback (e.g. extracted from MP4): lift contrast, feather edges, and screen-blend
    # dark background pixels so the atmospheric nebula & rim glow remain visible.
    fitted = _fit_cover(hero, cw, ch)
    enhanced = ImageEnhance.Contrast(fitted.convert("RGB")).enhance(1.12)
    enhanced = ImageEnhance.Color(enhanced).enhance(1.15)

    fg_arr = np.array(enhanced, dtype=np.float32)
    bg_arr = np.array(canvas.convert("RGB"), dtype=np.float32)

    # Radial edge feathering + luminance-aware blend so bright Manim geometry pops over nebula
    xs = np.linspace(-1.0, 1.0, cw, dtype=np.float32)
    ys = np.linspace(-1.0, 1.0, ch, dtype=np.float32)
    xx, yy = np.meshgrid(xs, ys)
    radial = np.clip(1.0 - 0.35 * (xx ** 2 + yy ** 2), 0.35, 1.0)
    lum = (0.299 * fg_arr[:, :, 0] + 0.587 * fg_arr[:, :, 1] + 0.114 * fg_arr[:, :, 2]) / 255.0
    fg_weight = np.clip(0.32 + 0.68 * np.power(np.clip(lum * 2.2, 0.0, 1.0), 0.75), 0.0, 1.0) * radial

    blended = bg_arr * (1.0 - fg_weight[:, :, None]) + fg_arr * fg_weight[:, :, None]
    return Image.fromarray(np.clip(blended, 0, 255).astype(np.uint8), mode="RGB").convert("RGBA")


def _draw_headline(
    img: Image.Image,
    headline: str,
    *,
    y_center: int,
    max_width: int,
    start_size: int,
    accent_fill: tuple[int, int, int, int] = GOLD_ACCENT_RGBA,
) -> Image.Image:
    clean = " ".join((headline or "").split()).strip()
    if not clean:
        return img

    if "|" in clean:
        lines = [part.strip() for part in clean.split("|") if part.strip()][:2]
    elif len(clean) > 16 and " " in clean:
        words = clean.split()
        mid = math.ceil(len(words) / 2)
        lines = [" ".join(words[:mid]), " ".join(words[mid:])]
    else:
        lines = [clean]

    w, h = img.size

    # Subtle localized dark scrim behind text band for effortless mobile legibility
    scrim = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(scrim)
    band_half = int(start_size * (1.45 if len(lines) > 1 else 0.95))
    y_top = max(0, y_center - band_half)
    y_bot = min(h - 1, y_center + band_half)
    for y in range(y_top, y_bot + 1):
        dist = abs(y - y_center) / max(1, band_half)
        alpha = int(135 * max(0.0, 1.0 - dist ** 1.8))
        sdraw.line([(0, y), (w, y)], fill=(4, 7, 18, alpha))
    img = Image.alpha_composite(img, scrim)

    probe_draw = ImageDraw.Draw(img)
    font_size = start_size
    font = _load_font(font_size)
    while font_size > 34:
        font = _load_font(font_size)
        widest = max(
            probe_draw.textbbox((0, 0), line, font=font)[2] - probe_draw.textbbox((0, 0), line, font=font)[0]
            for line in lines
        )
        if widest <= max_width:
            break
        font_size -= 6

    bboxes = [probe_draw.textbbox((0, 0), line, font=font) for line in lines]
    line_heights = [bb[3] - bb[1] for bb in bboxes]
    gap = int(font_size * 0.24)
    total_h = sum(line_heights) + gap * (len(lines) - 1)
    y_start = y_center - total_h // 2

    # Soft heavy drop shadow layer
    shadow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sh_draw = ImageDraw.Draw(shadow_layer)
    cur_y = y_start
    for line, bb, lh in zip(lines, bboxes, line_heights):
        tw = bb[2] - bb[0]
        x = (w - tw) // 2 - bb[0]
        sh_draw.text((x, cur_y - bb[1] + 8), line, font=font, fill=(0, 0, 0, 235))
        cur_y += lh + gap
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=12))
    img = Image.alpha_composite(img, shadow_layer)

    # Main high-contrast text with thick obsidian stroke
    draw = ImageDraw.Draw(img)
    stroke_w = max(4, font_size // 18)
    cur_y = y_start
    for idx, (line, bb, lh) in enumerate(zip(lines, bboxes, line_heights)):
        tw = bb[2] - bb[0]
        x = (w - tw) // 2 - bb[0]
        fill = accent_fill if (len(lines) > 1 and idx == len(lines) - 1) else WHITE_RGBA
        draw.text(
            (x, cur_y - bb[1]),
            line,
            font=font,
            fill=fill,
            stroke_width=stroke_w,
            stroke_fill=OBSIDIAN_STROKE_RGBA,
        )
        cur_y += lh + gap
    return img


def compose_long_thumbnail(
    hero_source: Path,
    dest: Path,
    headline: str = "",
    *,
    accent_hex: str = "#4CC9F0",
    secondary_hex: str = "#B388FF",
    bg_image: Path | None = None,
    timestamp_s: float | None = None,
    seed: int = 0,
) -> Path:
    """Compose a 1280x720 3-layer atmospheric YouTube Long thumbnail."""
    width, height = 1280, 720
    if bg_image is not None and Path(bg_image).is_file():
        bg = _fit_cover(Image.open(bg_image).convert("RGB"), width, height)
    else:
        bg = generate_atmospheric_bg(width, height, accent_hex=accent_hex, secondary_hex=secondary_hex, seed=seed)

    hero = extract_hero_frame(hero_source, timestamp_s=timestamp_s)
    has_headline = bool((headline or "").strip())
    canvas = _composite_hero(
        bg,
        hero,
        accent_hex=accent_hex,
        box_center_y=430 if has_headline else 360,
        max_w=1140,
        max_h=500 if has_headline else 620,
    )
    if has_headline:
        canvas = _draw_headline(
            canvas,
            headline,
            y_center=135,
            max_width=1120,
            start_size=108,
            accent_fill=GOLD_ACCENT_RGBA,
        )

    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(dest, format="PNG", optimize=True)
    return dest


def compose_short_cover(
    hero_source: Path,
    dest: Path,
    headline: str = "",
    *,
    accent_hex: str = "#FFD166",
    secondary_hex: str = "#4CC9F0",
    bg_image: Path | None = None,
    timestamp_s: float | None = None,
    seed: int = 1,
) -> Path:
    """Compose a 1080x1920 3-layer Shorts/TikTok cover with headline inside the 3:4 center safe zone."""
    width, height = 1080, 1920
    if bg_image is not None and Path(bg_image).is_file():
        bg = _fit_cover(Image.open(bg_image).convert("RGB"), width, height)
    else:
        bg = generate_atmospheric_bg(width, height, accent_hex=accent_hex, secondary_hex=secondary_hex, seed=seed)

    hero = extract_hero_frame(hero_source, timestamp_s=timestamp_s)
    has_headline = bool((headline or "").strip())
    canvas = _composite_hero(
        bg,
        hero,
        accent_hex=accent_hex,
        box_center_y=1120 if has_headline else 960,
        max_w=940,
        max_h=880 if has_headline else 1200,
    )
    if has_headline:
        # Strictly inside TikTok 3:4 center profile-grid crop (y = 240..1680)
        canvas = _draw_headline(
            canvas,
            headline,
            y_center=480,
            max_width=900,
            start_size=96,
            accent_fill=GOLD_ACCENT_RGBA,
        )

    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(dest, format="PNG", optimize=True)
    return dest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--long-hero", type=Path, default=None, help="Hero PNG or MP4 for 1280x720 Long thumbnail")
    parser.add_argument("--long-out", type=Path, default=None, help="Destination 1280x720 thumbnail PNG")
    parser.add_argument("--long-headline", default="", help="0-3 word headline ('|' splits 2 lines)")
    parser.add_argument("--long-accent", default="#4CC9F0")
    parser.add_argument("--long-secondary", default="#B388FF")
    parser.add_argument("--long-bg", type=Path, default=None)
    parser.add_argument("--long-time", type=float, default=None)
    parser.add_argument("--short-hero", type=Path, default=None, help="Hero PNG or MP4 for 1080x1920 Short cover")
    parser.add_argument("--short-out", type=Path, default=None, help="Destination 1080x1920 cover PNG")
    parser.add_argument("--short-headline", default="", help="0-3 word headline inside 3:4 safe zone")
    parser.add_argument("--short-accent", default="#FFD166")
    parser.add_argument("--short-secondary", default="#4CC9F0")
    parser.add_argument("--short-bg", type=Path, default=None)
    parser.add_argument("--short-time", type=float, default=None)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)

    built: list[str] = []
    if args.long_hero and args.long_out:
        built.append(
            str(
                compose_long_thumbnail(
                    args.long_hero,
                    args.long_out,
                    args.long_headline,
                    accent_hex=args.long_accent,
                    secondary_hex=args.long_secondary,
                    bg_image=args.long_bg,
                    timestamp_s=args.long_time,
                    seed=args.seed,
                )
            )
        )
    if args.short_hero and args.short_out:
        built.append(
            str(
                compose_short_cover(
                    args.short_hero,
                    args.short_out,
                    args.short_headline,
                    accent_hex=args.short_accent,
                    secondary_hex=args.short_secondary,
                    bg_image=args.short_bg,
                    timestamp_s=args.short_time,
                    seed=args.seed + 1,
                )
            )
        )
    if not built:
        raise SystemExit("Provide --long-hero/--long-out and/or --short-hero/--short-out")
    print("Composed:", ", ".join(built))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
