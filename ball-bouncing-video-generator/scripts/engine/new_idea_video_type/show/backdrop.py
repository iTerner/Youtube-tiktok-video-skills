"""Static layer: starfield, neon shafts, and the title block."""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from new_idea_video_type import constants as C
from new_idea_video_type import gfx
from new_idea_video_type.show import layout as L
from new_idea_video_type.show.layout import center_frame, center_x, shafts

SS = 2
BG_CENTER = (14, 21, 44)
BG_EDGE = (2, 3, 9)
METAL = (196, 206, 222)
METAL_DARK = (22, 28, 40)
CHANCE_GRAY = (150, 160, 180)
TICK_STEP = (L.FLOOR_Y_LAST - L.FLOOR_Y_FIRST) / (12 - 1) / 2
CONNECTOR_Y = (L.SHAFT_TOP + L.SHAFT_BOTTOM) // 2


def _background() -> np.ndarray:
    h, w = C.HEIGHT, C.WIDTH
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.sqrt(((xx - w / 2) / 1050.0) ** 2 + ((yy - 900) / 1250.0) ** 2)
    k = np.clip(r, 0, 1) ** 1.25
    center, edge = gfx.rgb01(BG_CENTER), gfx.rgb01(BG_EDGE)
    canvas = center + (edge - center) * k[..., None]
    nebula = (
        (gfx.rgb01((40, 80, 170)), 230, 700, 520, 0.05),
        (gfx.rgb01((200, 90, 40)), 860, 1250, 560, 0.035),
        (gfx.rgb01((90, 60, 160)), 540, 1800, 600, 0.03),
    )
    for color, cx, cy, rad, gain in nebula:
        d2 = ((xx - cx) ** 2 + (yy - cy) ** 2) / (rad * rad)
        canvas += np.exp(-d2)[..., None] * color * gain
    rng = np.random.default_rng(11)
    for _ in range(320):
        x, y = rng.uniform(0, w), rng.uniform(0, h)
        b = min(1.0, rng.exponential(0.28) + 0.08)
        size = 0.8 + 1.6 * b + rng.uniform(0, 0.6)
        tint = gfx.mix((0.85, 0.9, 1.0), (1.0, 0.92, 0.8), rng.random())
        gfx.add_mask(canvas, gfx.glow_mask(size, 1.7), tint, x, y, b * 0.9)
        if b > 0.75:
            gfx.add_mask(canvas, gfx.ellipse_glow(size * 5, 0.9), tint, x, y, 0.35 * b)
            gfx.add_mask(canvas, gfx.ellipse_glow(0.9, size * 5), tint, x, y, 0.35 * b)
    vig = 1.0 - 0.55 * np.clip((r - 0.45) / 0.65, 0, 1) ** 1.6
    canvas *= vig[..., None]
    return canvas.astype(np.float32)


def _sbox(box) -> list[float]:
    return [v * SS for v in box]


def _rounded_mask(box, radius) -> np.ndarray:
    img = Image.new("L", (C.WIDTH * SS, C.HEIGHT * SS), 0)
    ImageDraw.Draw(img).rounded_rectangle(_sbox(box), radius=radius * SS, fill=255)
    return gfx.downsample(np.asarray(img, np.float32) / 255.0, SS)


def _interior(canvas: np.ndarray, box, color) -> None:
    x0, y0, x1, y1 = box
    inset = (x0 + 3, y0 + 3, x1 - 3, y1 - 3)
    m = _rounded_mask(inset, L.SHAFT_RADIUS - 3)
    c = gfx.rgb01(color)
    dark = gfx.rgb01((5, 8, 17))
    yy = np.arange(C.HEIGHT, dtype=np.float32)
    v = np.clip((yy - y0) / (y1 - y0), 0, 1)
    tint = 0.075 - 0.04 * v
    fill = dark[None, :] + (c[None, :] - dark[None, :]) * tint[:, None]
    fill = np.broadcast_to(fill[:, None, :], canvas.shape).copy()
    xs = np.arange(C.WIDTH)
    grid = ((xs - x0) % 28 == 0) & (xs > x0 + 12) & (xs < x1 - 12)
    fill[:, grid] += c * 0.022
    rows = (np.arange(C.HEIGHT) - y0) % 4 == 0
    fill[rows] *= 0.93
    a = m[..., None] * 0.94
    canvas *= 1 - a
    canvas += fill * a


def _neon_layer(boxes_colors) -> Image.Image:
    """All bright frame details for every shaft and the connector in each gap, at SS scale."""
    img = Image.new("RGBA", (C.WIDTH * SS, C.HEIGHT * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s = SS
    for box, color, outer_side in boxes_colors:
        x0, y0, x1, y1 = box
        c = tuple(color)
        hot = tuple(int(v) for v in gfx.mix(color, (255, 255, 255), 0.45) * 1)
        d.rounded_rectangle(_sbox(box), radius=L.SHAFT_RADIUS * s, outline=c + (255,), width=4 * s)
        d.rounded_rectangle(
            _sbox((x0 + 8, y0 + 8, x1 - 8, y1 - 8)),
            radius=(L.SHAFT_RADIUS - 7) * s,
            outline=c + (120,),
            width=int(1.5 * s),
        )
        arm = 40
        for cx, cy, sx, sy in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
            ox, oy = cx - 7 * sx, cy - 7 * sy
            d.line(_sbox((ox, oy + sy * L.SHAFT_RADIUS, ox, oy + sy * arm)), fill=hot + (255,), width=3 * s)
            d.line(_sbox((ox + sx * L.SHAFT_RADIUS, oy, ox + sx * arm, oy)), fill=hot + (255,), width=3 * s)
        for top in (True, False):
            by0 = y0 + L.CAP_INSET if top else y1 - L.CAP_INSET - L.CAP_H
            by1 = by0 + L.CAP_H
            bx0, bx1 = x0 + 14, x1 - 14
            d.rounded_rectangle(_sbox((bx0, by0, bx1, by1)), radius=5 * s,
                                fill=c + (46,), outline=c + (220,), width=2 * s)
            pad = 32 if (x1 - x0) >= 400 else 12
            seg_l, seg_r = bx0 + pad, bx1 - pad
            n = 10
            gap = 5
            seg_w = (seg_r - seg_l - gap * (n - 1)) / n
            if seg_w >= 2:
                for i in range(n):
                    sx0 = seg_l + i * (seg_w + gap)
                    alpha = 150 if i % 3 else 215
                    d.polygon(
                        [(v * s) for v in (sx0 + 4, by0 + 6, sx0 + seg_w, by0 + 6,
                                           sx0 + seg_w - 4, by1 - 6, sx0, by1 - 6)],
                        fill=c + (alpha,),
                    )
            for rx in (bx0 + 15, bx1 - 15):
                ry = (by0 + by1) / 2
                d.ellipse(_sbox((rx - 6, ry - 6, rx + 6, ry + 6)), fill=METAL_DARK + (255,),
                          outline=METAL + (255,), width=int(1.5 * s))
                d.ellipse(_sbox((rx - 2.5, ry - 2.5, rx + 1.0, ry + 1.0)), fill=(240, 244, 250, 255))
        if outer_side != 0:
            edge = x0 if outer_side < 0 else x1
            i = 0
            y = y0 + 64.0
            while y < y1 - 60:
                length = 16 if i % 2 == 0 else 8
                alpha = 200 if i % 2 == 0 else 120
                xa = edge + outer_side * 9
                d.line(_sbox((xa, y, xa + outer_side * length, y)), fill=c + (alpha,), width=2 * s)
                y += TICK_STEP
                i += 1
        for bx in (x0, x1):
            for byy in (y0 + 92, (y0 + y1) / 2 - 150, (y0 + y1) / 2 + 150, y1 - 92):
                d.ellipse(_sbox((bx - 7, byy - 7, bx + 7, byy + 7)), fill=METAL_DARK + (255,),
                          outline=c + (255,), width=2 * s)
                d.ellipse(_sbox((bx - 3, byy - 3, bx + 1, byy + 1)), fill=(235, 240, 250, 255))
    for left, right in zip(boxes_colors, boxes_colors[1:]):
        cy = CONNECTOR_Y
        lx, rx = left[0][2] + 3, right[0][0] - 3
        d.line(_sbox((lx, cy, rx, cy)), fill=(160, 175, 200, 255), width=3 * s)
        for off in (-9, 9):
            d.line(_sbox((lx + 14, cy + off, rx - 14, cy + off)), fill=(120, 135, 160, 140), width=1 * s)
        cx = (lx + rx) / 2
        d.ellipse(_sbox((cx - 17, cy - 17, cx + 17, cy + 17)), fill=(10, 14, 24, 255),
                  outline=(210, 220, 236, 255), width=3 * s)
        d.ellipse(_sbox((cx - 7, cy - 7, cx + 7, cy + 7)), fill=(236, 242, 250, 255))
    return img


def _composite_neon(canvas: np.ndarray, layer_ss: Image.Image) -> None:
    layer = layer_ss.resize((C.WIDTH, C.HEIGHT), Image.LANCZOS)
    arr = np.asarray(layer, np.float32) / 255.0
    a = arr[..., 3:4]
    prem = arr[..., :3] * a
    prem_img = Image.fromarray((np.clip(prem, 0, 1) * 255).astype(np.uint8), "RGB")
    for radius, gain in ((5, 0.9), (16, 0.55), (42, 0.35)):
        g = np.asarray(prem_img.filter(ImageFilter.GaussianBlur(radius)), np.float32) / 255.0
        canvas += g * gain
    canvas *= 1 - a
    canvas += prem


def _rule_line(canvas: np.ndarray) -> None:
    w = 300
    xs = np.linspace(-1, 1, w)
    fade = np.clip(1 - np.abs(xs) ** 3, 0, 1)
    fade[np.abs(xs) < 0.04] = 0
    mask = np.zeros((5, w), np.float32)
    mask[2] = fade
    mask[1] = mask[3] = fade * 0.25
    gfx.add_mask(canvas, mask, gfx.rgb01((150, 160, 180)), center_frame(), L.RULE_LINE_Y, 0.8)
    for dx in (-8, 8):
        gfx.add_mask(canvas, gfx.glow_mask(2.2, 1.5), gfx.rgb01(C.ORANGE), center_frame() + dx, L.RULE_LINE_Y, 1.0)


def build(title, rule, chance, names: tuple[str, ...], colors: tuple[tuple[int, int, int], ...]) -> np.ndarray:
    """Starfield and one shaft per lane. `names` are the lanes' start counts."""
    title1, title2 = title
    boxes = shafts(len(names))
    canvas = _background()
    for box, color in zip(boxes, colors):
        _interior(canvas, box, color)
    sides = []
    last = len(boxes) - 1
    for index, (box, color) in enumerate(zip(boxes, colors)):
        side = -1 if index == 0 else 1 if index == last else 0
        sides.append((box, color, side))
    _composite_neon(canvas, _neon_layer(tuple(sides)))
    gfx.over(canvas, gfx.fit(gfx.text(title1, "title1", C.WHITE, glow=0.22, glow_radius=16,
                                      glow_color=(140, 175, 255), shadow=0.7), 1040),
             center_frame(), L.TITLE1_Y)
    gfx.over(canvas, gfx.fit(gfx.text(title2, "title2", C.ORANGE, glow=0.55, glow_radius=20,
                                      shadow=0.7), 1040), center_frame(), L.TITLE2_Y)
    gfx.over(canvas, gfx.text(rule, "rule", C.RULE, tracking=3.0), center_frame(), L.RULE_Y)
    if rule:
        _rule_line(canvas)
    gfx.over(canvas, gfx.fit(gfx.text(chance, "chance", CHANCE_GRAY, tracking=2.0), 1020),
             center_frame(), L.CHANCE_Y)
    for box, color, label in zip(boxes, colors, names):
        fit_w = 460 if box[2] - box[0] >= 400 else box[2] - box[0] - 8
        gfx.over(canvas, gfx.fit(gfx.text(label, "label", color, glow=0.5, glow_radius=12), fit_w),
                 center_x(box), L.LABEL_Y)
    rng = np.random.default_rng(5)
    canvas += rng.uniform(-0.5, 0.5, canvas.shape).astype(np.float32) / 255.0
    return canvas.astype(np.float32)
