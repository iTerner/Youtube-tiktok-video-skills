"""Float canvas compositing and pre-rendered sprites.

Canvases are float32 HxWx3 arrays in 0..1. Sprites carry premultiplied RGB,
alpha, and an anchor (the pixel that lands on the requested center).
"""

from __future__ import annotations

import math
import os
import sys
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from numba import njit
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from new_idea_video_type import constants as C

FONT_BAHNSCHRIFT = C.FONT_BAHNSCHRIFT
LIGHT = np.array([-0.48, -0.62, 0.62])
LIGHT = LIGHT / np.linalg.norm(LIGHT)
HALF = LIGHT + np.array([0.0, 0.0, 1.0])
HALF = HALF / np.linalg.norm(HALF)


@dataclass(frozen=True)
class Sprite:
    rgb: np.ndarray
    a: np.ndarray
    ax: float
    ay: float

    @property
    def w(self) -> int:
        return self.a.shape[1]

    @property
    def h(self) -> int:
        return self.a.shape[0]


def rgb01(color: tuple[int, int, int]) -> np.ndarray:
    return np.array(color, np.float32) / 255.0


def mix(a, b, amount: float) -> np.ndarray:
    """amount=0 gives a, 1 gives b."""
    a = np.asarray(a, np.float32)
    b = np.asarray(b, np.float32)
    return a + (b - a) * amount


# ---------------------------------------------------------------- compositing


def _clip(canvas: np.ndarray, x: int, y: int, w: int, h: int):
    ch, cw = canvas.shape[:2]
    x0, y0 = max(x, 0), max(y, 0)
    x1, y1 = min(x + w, cw), min(y + h, ch)
    if x0 >= x1 or y0 >= y1:
        return None
    return x0, y0, x1, y1, x0 - x, y0 - y


def over(canvas: np.ndarray, sprite: Sprite, cx: float, cy: float, alpha: float = 1.0) -> None:
    """Alpha-composite `sprite` with its anchor on (cx, cy)."""
    if alpha <= 0.003:
        return
    x = int(round(cx - sprite.ax))
    y = int(round(cy - sprite.ay))
    box = _clip(canvas, x, y, sprite.w, sprite.h)
    if box is None:
        return
    x0, y0, x1, y1, sx, sy = box
    h, w = y1 - y0, x1 - x0
    a = sprite.a[sy:sy + h, sx:sx + w, None]
    rgb = sprite.rgb[sy:sy + h, sx:sx + w]
    region = canvas[y0:y1, x0:x1]
    if alpha >= 0.999:
        region *= 1.0 - a
        region += rgb
    else:
        region *= 1.0 - a * alpha
        region += rgb * alpha


@njit(cache=True)
def _tint(region, mask, tint):
    for y in range(mask.shape[0]):
        for x in range(mask.shape[1]):
            for c in range(3):
                region[y, x, c] += mask[y, x] * tint[c]


def add_mask(canvas: np.ndarray, mask: np.ndarray, color: np.ndarray,
             cx: float, cy: float, gain: float = 1.0) -> None:
    """Additive stamp of a single-channel mask tinted by `color`."""
    if gain <= 0.002:
        return
    h, w = mask.shape
    x = int(round(cx - w / 2))
    y = int(round(cy - h / 2))
    box = _clip(canvas, x, y, w, h)
    if box is None:
        return
    x0, y0, x1, y1, sx, sy = box
    m = mask[sy:sy + (y1 - y0), sx:sx + (x1 - x0), None]
    tint = np.asarray(color, np.float32) * gain
    _tint(canvas[y0:y1, x0:x1], m[:, :, 0], tint)


def scaled(sprite: Sprite, sx: float, sy: float | None = None) -> Sprite:
    """Resample a sprite. Used for pops and squash; sprites are small."""
    sy = sx if sy is None else sy
    if abs(sx - 1) < 0.01 and abs(sy - 1) < 0.01:
        return sprite
    w = max(1, int(round(sprite.w * sx)))
    h = max(1, int(round(sprite.h * sy)))
    rgba = np.dstack([sprite.rgb, sprite.a])
    out = []
    for c in range(4):
        img = Image.fromarray(rgba[..., c].astype(np.float32), mode="F")
        out.append(np.asarray(img.resize((w, h), Image.BICUBIC), np.float32))
    rgb = np.clip(np.dstack(out[:3]), 0, None)
    a = np.clip(out[3], 0, 1)
    return Sprite(rgb, a, sprite.ax * w / sprite.w, sprite.ay * h / sprite.h)


def fit(sprite: Sprite, max_w: float) -> Sprite:
    if sprite.w <= max_w:
        return sprite
    return scaled(sprite, max_w / sprite.w)


def from_rgba_image(img: Image.Image, ax: float, ay: float) -> Sprite:
    arr = np.asarray(img.convert("RGBA"), np.float32) / 255.0
    a = arr[..., 3]
    return Sprite(arr[..., :3] * a[..., None], a, ax, ay)


def blur(mask: np.ndarray, radius: float) -> np.ndarray:
    img = Image.fromarray((np.clip(mask, 0, 1) * 255).astype(np.uint8), mode="L")
    pad = int(radius * 3)
    if pad:
        big = Image.new("L", (img.width + 2 * pad, img.height + 2 * pad), 0)
        big.paste(img, (pad, pad))
        img = big
    out = img.filter(ImageFilter.GaussianBlur(radius))
    return np.asarray(out, np.float32) / 255.0


def downsample(arr: np.ndarray, factor: int) -> np.ndarray:
    h, w = arr.shape[:2]
    h2, w2 = h // factor, w // factor
    arr = arr[: h2 * factor, : w2 * factor]
    shape = (h2, factor, w2, factor) + arr.shape[2:]
    return arr.reshape(shape).mean(axis=(1, 3))


# ---------------------------------------------------------------- glows


@lru_cache(maxsize=None)
def glow_mask(radius: float, falloff: float = 2.0) -> np.ndarray:
    """Soft radial light, 1 at the center. `radius` is roughly where it fades out."""
    n = int(math.ceil(radius * 2.2)) | 1
    c = (n - 1) / 2
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    d = np.sqrt((xx - c) ** 2 + (yy - c) ** 2) / radius
    return np.exp(-(d * falloff) ** 2).astype(np.float32)


@lru_cache(maxsize=None)
def ellipse_glow(rx: float, ry: float) -> np.ndarray:
    w = int(math.ceil(rx * 2.4)) | 1
    h = int(math.ceil(ry * 2.4)) | 1
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = ((xx - (w - 1) / 2) / rx) ** 2 + ((yy - (h - 1) / 2) / ry) ** 2
    return np.exp(-2.2 * d).astype(np.float32)


@lru_cache(maxsize=64)
def ring_mask(rx: float, ry: float, width: float) -> np.ndarray:
    """Flat shockwave ring seen at a low angle."""
    w = int(math.ceil(rx * 2 + width * 6)) | 1
    h = int(math.ceil(ry * 2 + width * 6)) | 1
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx - (w - 1) / 2) / rx
    ny = (yy - (h - 1) / 2) / ry
    d = (np.sqrt(nx * nx + ny * ny) - 1.0) * rx
    return np.exp(-((d / width) ** 2)).astype(np.float32)


@lru_cache(maxsize=None)
def spark_mask(size: int) -> np.ndarray:
    """Bright core plus halo, for additive spark dots."""
    core = glow_mask(1.2 + size * 0.7, 1.6)
    halo = glow_mask(3.0 + size * 1.6, 1.4)
    n = halo.shape[0]
    out = halo * 0.35
    o = (n - core.shape[0]) // 2
    out[o:o + core.shape[0], o:o + core.shape[0]] += core
    return out


# ---------------------------------------------------------------- spheres


def _grid(w: int, h: int, ss: int, cx: float, cy: float):
    ys = (np.arange(h * ss, dtype=np.float32) + 0.5) / ss - cy
    xs = (np.arange(w * ss, dtype=np.float32) + 0.5) / ss - cx
    return np.meshgrid(xs, ys)


def _finish(col: np.ndarray, alpha: np.ndarray, ss: int, ax: float, ay: float) -> Sprite:
    prem = col * alpha[..., None]
    rgb = downsample(prem, ss).astype(np.float32)
    a = downsample(alpha, ss).astype(np.float32)
    return Sprite(rgb, a, ax, ay)


def sphere(rx: float, ry: float, color: tuple[int, int, int], *, gloss: float = 1.0,
           rim: tuple[int, int, int] | None = None, texture: np.ndarray | None = None,
           ss: int = 4) -> Sprite:
    """Glossy shaded ellipsoid: key light top-left, colored rim light bottom-right."""
    w = int(math.ceil(rx)) * 2 + 4
    h = int(math.ceil(ry)) * 2 + 4
    cx, cy = w / 2, h / 2
    xx, yy = _grid(w, h, ss, cx, cy)
    u = xx / rx
    v = yy / ry
    d2 = u * u + v * v
    inside = (d2 <= 1.0).astype(np.float32)
    nz = np.sqrt(np.clip(1.0 - d2, 0.0, 1.0))
    diff = np.clip(u * LIGHT[0] + v * LIGHT[1] + nz * LIGHT[2], 0, 1)
    ndh = np.clip(u * HALF[0] + v * HALF[1] + nz * HALF[2], 0, 1)
    base = rgb01(color)
    shade = 0.16 + 0.95 * diff**1.1
    if texture is not None:
        tex = np.asarray(
            Image.fromarray(texture).resize((w * ss, h * ss), Image.BILINEAR), np.float32
        ) / 255.0
        shade = shade * (0.65 + 0.55 * tex)
    col = base[None, None, :] * shade[..., None]
    spec = (ndh**60 * 1.1 + ndh**12 * 0.18) * gloss
    col += spec[..., None] * np.array([1.0, 0.98, 0.95], np.float32)
    if rim is not None:
        rim_amt = np.clip((u * 0.6 + v * 0.8), 0, 1) * (1 - nz) ** 1.5
        col += rim_amt[..., None] * rgb01(rim) * 0.9
    col *= (0.55 + 0.45 * nz**0.35)[..., None]
    return _finish(np.clip(col, 0, 1.6), inside, ss, cx, cy)


def bullet(half_w: float, half_h: float, color: tuple[int, int, int], ss: int = 4) -> Sprite:
    """Nose-down bullet: flat rimmed base on top, ogive nose at the bottom."""
    w = int(math.ceil(half_w)) * 2 + 6
    h = int(math.ceil(half_h)) * 2 + 6
    cx, cy = w / 2, h / 2
    xx, yy = _grid(w, h, ss, cx, cy)
    top = -half_h
    nose_len = half_h * 0.85
    nose_start = half_h - nose_len
    rel = np.clip((yy - nose_start) / nose_len, 0, 1)
    ogive = np.clip(1 - rel**2.2, 0, 1) ** 0.55
    half = np.where(yy < nose_start, half_w, half_w * ogive)
    rim_band = (yy >= top) & (yy < top + half_h * 0.16)
    half = np.where(rim_band, half_w * 1.06, half)
    inside = ((yy >= top) & (yy <= half_h) & (np.abs(xx) <= half)).astype(np.float32)
    u = np.clip(xx / np.maximum(half, 1e-3), -1, 1)
    nz = np.sqrt(np.clip(1 - u * u, 0, 1))
    tilt = np.where(yy > nose_start, rel * 0.8, 0.0)
    ny = tilt
    norm = np.sqrt(u * u + ny * ny + nz * nz) + 1e-6
    nx, ny, nz2 = u / norm, ny / norm, nz / norm
    diff = np.clip(nx * LIGHT[0] + ny * LIGHT[1] + nz2 * LIGHT[2], 0, 1)
    ndh = np.clip(nx * HALF[0] + ny * HALF[1] + nz2 * HALF[2], 0, 1)
    base = rgb01(color)
    col = base[None, None, :] * (0.14 + 0.95 * diff)[..., None]
    col += (ndh**40 * 1.5 + ndh**8 * 0.2)[..., None]
    groove = (np.abs(yy - (nose_start - half_h * 0.08)) < 1.2) | (np.abs(yy - (top + half_h * 0.16)) < 1.0)
    col *= np.where(groove, 0.45, 1.0)[..., None]
    col *= (0.6 + 0.4 * nz**0.4)[..., None]
    rim = np.clip(u, 0, 1) ** 3 * 0.55
    col += rim[..., None] * np.array([0.7, 0.88, 1.0], np.float32)
    return _finish(np.clip(col, 0, 1.6), inside, ss, cx, cy)


@lru_cache(maxsize=None)
def rock_texture(seed: int = 3, n: int = 64) -> np.ndarray:
    rng = np.random.default_rng(seed)
    acc = np.zeros((n, n), np.float32)
    for octave, amp in ((4, 0.55), (8, 0.25), (16, 0.15), (32, 0.08)):
        small = rng.random((octave, octave)).astype(np.float32)
        img = Image.fromarray((small * 255).astype(np.uint8)).resize((n, n), Image.BICUBIC)
        acc += amp * np.asarray(img, np.float32) / 255.0
    acc = (acc - acc.min()) / (acc.max() - acc.min() + 1e-6)
    return (acc * 255).astype(np.uint8)


# ---------------------------------------------------------------- pellets


@dataclass(frozen=True)
class PelletStamp:
    """Per-pixel table for one pellet size: offsets, height, shading, coverage."""

    dy: np.ndarray
    dx: np.ndarray
    height: np.ndarray
    lum: np.ndarray
    spec: np.ndarray
    alpha: np.ndarray


@lru_cache(maxsize=None)
def pellet_stamp(radius: float, gloss: float, ss: int = 4) -> PelletStamp:
    k = int(math.ceil(radius)) + 1
    n = 2 * k + 1
    offs = (np.arange(n * ss, dtype=np.float32) + 0.5) / ss - (k + 0.5)
    xx, yy = np.meshgrid(offs, offs)
    u = xx / radius
    v = yy / radius
    d2 = u * u + v * v
    inside = (d2 <= 1).astype(np.float32)
    nz = np.sqrt(np.clip(1 - d2, 0, 1))
    diff = np.clip(u * LIGHT[0] + v * LIGHT[1] + nz * LIGHT[2], 0, 1)
    ndh = np.clip(u * HALF[0] + v * HALF[1] + nz * HALF[2], 0, 1)
    lum = (0.10 + 1.05 * diff**1.15) * (0.6 + 0.4 * nz**0.4)
    spec = gloss * (ndh**28 * 0.95 + ndh**6 * 0.06)
    alpha = downsample(inside, ss)
    lum_d = downsample(lum * inside, ss) / np.maximum(alpha, 1e-6)
    spec_d = downsample(spec * inside, ss) / np.maximum(alpha, 1e-6)
    height = downsample(nz * inside, ss) / np.maximum(alpha, 1e-6)
    yy_i, xx_i = np.mgrid[-k:k + 1, -k:k + 1]
    keep = alpha > 0.03
    return PelletStamp(
        dy=yy_i[keep].astype(np.int64),
        dx=xx_i[keep].astype(np.int64),
        height=(height[keep] * radius).astype(np.float32),
        lum=lum_d[keep].astype(np.float32),
        spec=spec_d[keep].astype(np.float32),
        alpha=np.clip(alpha[keep] * 1.08, 0, 1).astype(np.float32),
    )


# ---------------------------------------------------------------- fonts & text


def _require_fonts() -> None:
    for path in (C.FONT_IMPACT, C.FONT_ARIAL_BOLD, C.FONT_ARIAL):
        if not os.path.isfile(path):
            sys.stderr.write(f"missing font: {path}\n")
            raise FileNotFoundError(path)


def _hud_font(size: int, weight: str) -> ImageFont.FreeTypeFont:
    if os.path.isfile(FONT_BAHNSCHRIFT):
        try:
            font = ImageFont.truetype(FONT_BAHNSCHRIFT, size)
            font.set_variation_by_name(weight)
            return font
        except (OSError, ValueError):
            pass
    path = C.FONT_ARIAL if weight in ("Regular", "Light") else C.FONT_ARIAL_BOLD
    return ImageFont.truetype(path, size)


@lru_cache(maxsize=None)
def font(key: str) -> ImageFont.FreeTypeFont:
    _require_fonts()
    impact = {
        "title1": 104,
        "title2": 122,
        "label": 58,
        "progress": 46,
        "win": 104,
    }
    hud = {
        "rule": (31, "SemiBold"),
        "chance": (28, "Regular"),
        "damage": (31, "Bold"),
        "hp": (27, "Bold"),
        "num": (21, "SemiBold"),
        "margin": (36, "SemiBold"),
    }
    if key in impact:
        return ImageFont.truetype(C.FONT_IMPACT, impact[key])
    size, weight = hud[key]
    return _hud_font(size, weight)


def _text_mask(text: str, fnt: ImageFont.FreeTypeFont, tracking: float, pad: int):
    if tracking:
        advances = [fnt.getlength(ch) for ch in text]
        total = sum(advances) + tracking * (len(text) - 1)
        asc, desc = fnt.getmetrics()
        w = int(math.ceil(total)) + 2 * pad
        h = asc + desc + 2 * pad
        img = Image.new("L", (w, h), 0)
        d = ImageDraw.Draw(img)
        x = pad
        for ch, adv in zip(text, advances):
            d.text((x, pad), ch, font=fnt, fill=255)
            x += adv + tracking
        bbox = img.getbbox() or (0, 0, w, h)
        ax = (bbox[0] + bbox[2]) / 2
        ay = (bbox[1] + bbox[3]) / 2
        return img, ax, ay
    l, t, r, b = fnt.getbbox(text, anchor="mm")
    w = int(r - l) + 2 * pad
    h = int(b - t) + 2 * pad
    img = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(img)
    d.text((pad - l, pad - t), text, font=fnt, fill=255, anchor="mm")
    return img, pad - l, pad - t


@lru_cache(maxsize=4096)
def text(content: str, key: str, color: tuple[int, int, int], glow: float = 0.0,
         glow_radius: float = 10.0, glow_color: tuple[int, int, int] | None = None,
         tracking: float = 0.0, shadow: float = 0.0) -> Sprite:
    """Anti-aliased text with optional soft glow and drop shadow, anchored at its center."""
    fnt = font(key)
    pad = int(glow_radius * 2.5) + 6 if (glow or shadow) else 4
    img, ax, ay = _text_mask(content, fnt, tracking, pad)
    a = np.asarray(img, np.float32) / 255.0
    rgb = a[..., None] * rgb01(color)
    alpha = a.copy()
    if glow:
        g = np.asarray(img.filter(ImageFilter.GaussianBlur(glow_radius)), np.float32) / 255.0
        g = np.clip(g * glow, 0, 1)
        gc = rgb01(glow_color or color)
        rgb = rgb + (1 - alpha)[..., None] * g[..., None] * gc
        alpha = alpha + (1 - alpha) * g
    if shadow:
        sh = np.asarray(img.filter(ImageFilter.GaussianBlur(4)), np.float32) / 255.0
        sh = np.roll(sh, (4, 0), axis=(0, 1)) * shadow
        alpha = alpha + (1 - alpha) * sh
    return Sprite(rgb.astype(np.float32), alpha.astype(np.float32), ax, ay)


@lru_cache(maxsize=2048)
def pill(content: str, color: tuple[int, int, int]) -> Sprite:
    """Dark rounded label with a neon border and a soft halo."""
    fnt = font("hp")
    l, t, r, b = fnt.getbbox(content, anchor="mm")
    tw, th = r - l, b - t
    ss = 3
    pad_x, pad_y, halo = 16, 9, 14
    w = int(tw + 2 * pad_x + 2 * halo)
    h = int(th + 2 * pad_y + 2 * halo)
    box = (halo, halo, w - halo, h - halo)
    big = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    rad = (box[3] - box[1]) / 2
    sbox = tuple(v * ss for v in box)
    d.rounded_rectangle(sbox, radius=rad * ss, fill=(6, 9, 18, 235),
                        outline=tuple(color) + (255,), width=int(2.2 * ss))
    body = big.resize((w, h), Image.LANCZOS)
    border = Image.new("L", (w, h), 0)
    ImageDraw.Draw(border).rounded_rectangle(box, radius=rad, outline=255, width=3)
    halo_mask = np.asarray(border.filter(ImageFilter.GaussianBlur(6)), np.float32) / 255.0
    sprite = from_rgba_image(body, w / 2, h / 2)
    g = np.clip(halo_mask * 0.9, 0, 1)
    rgb = sprite.rgb + (1 - sprite.a)[..., None] * g[..., None] * rgb01(color)
    a = sprite.a + (1 - sprite.a) * g
    label = Image.new("L", (w, h), 0)
    ImageDraw.Draw(label).text((w / 2, h / 2 + 1), content, font=fnt, fill=255, anchor="mm")
    la = np.asarray(label, np.float32)[..., None] / 255.0
    ink = mix(rgb01((255, 255, 255)), rgb01(color), 0.25)
    rgb = rgb * (1 - la) + la * ink
    a = a + (1 - a) * la[..., 0]
    return Sprite(rgb.astype(np.float32), a.astype(np.float32), w / 2, h / 2)
