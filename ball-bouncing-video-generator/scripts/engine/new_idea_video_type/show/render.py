"""One frame of a race. The Timeline says what happened; this module only paints it."""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from numba import njit
from PIL import Image, ImageDraw, ImageFilter

from new_idea_video_type import constants as C
from new_idea_video_type import gfx
from new_idea_video_type.race.spec import Race
from new_idea_video_type.race.timeline import LaneTimeline, Timeline
from new_idea_video_type.show import backdrop
from new_idea_video_type.show import layout as L
from new_idea_video_type.show.crowd import (
    PELLET_RADIUS,
    ball_x,
    crowd_at,
    field as crowd_field,
    hero_knots,
    hit_knots,
    pose_at,
    scripted_knots,
    weight_label,
)
from new_idea_video_type.show.effects import burst, camera_shake, shards, spark_stream
from new_idea_video_type.show.hud import Card, HudFrame, LaneHud, hud_frame, live_name
from new_idea_video_type.show.layout import center_frame, lane_rgb, shafts
from new_idea_video_type.show.timemap import TimeMap

BLUE = gfx.rgb01(C.BLUE)
ORANGE = gfx.rgb01(C.ORANGE)
WHITE = gfx.rgb01(C.WHITE)
ICE = gfx.rgb01((205, 236, 255))
EMBER = gfx.rgb01((255, 214, 150))
_HIGHLIGHT = {
    C.BLUE: ICE,
    C.ORANGE: EMBER,
    C.GREEN: gfx.rgb01((210, 255, 226)),
    C.PINK: gfx.rgb01((255, 214, 236)),
}
BG_EDGE = np.array(backdrop.BG_EDGE, np.uint8)
WIN_POP_S = 0.32
SHARD_G = 2600.0
SHARD_LIFE = 0.9


@dataclass(frozen=True)
class Actor:
    half_w: float
    half_h: float
    drift: float


ACTORS = {
    "circle": Actor(34.0, 34.0, 92.0),
    "boulder": Actor(42.0, 42.0, 80.0),
    "bullet": Actor(19.0, 50.0, 100.0),
}


@dataclass(frozen=True)
class PelletLook:
    radii: tuple[float, float]
    gloss: float
    palette: tuple[tuple[int, int, int], ...]


PELLETS = {
    "circle": PelletLook(
        (3.1, 2.7), 1.0,
        ((255, 122, 48), (255, 150, 62), (232, 92, 34), (255, 172, 92), (214, 78, 30)),
    ),
    "pellet": PelletLook(
        (3.0, 2.6), 1.4,
        ((240, 132, 64), (214, 108, 52), (255, 164, 88), (196, 92, 44), (255, 140, 66)),
    ),
}


# ---------------------------------------------------------------- caches

_BASES: dict[tuple, np.ndarray] = {}


def _hot(color: tuple[int, int, int]):
    return _HIGHLIGHT.get(color, ICE)


def _base(hud: HudFrame, race: Race) -> np.ndarray:
    """Backdrop cached on the title, the rule, the chance line, and the start names."""
    names = tuple(live_name(spec.count, spec.label) for spec in race.lanes)
    colors = tuple(lane_rgb(spec.color, number) for number, spec in enumerate(race.lanes, start=1))
    key = (hud.title, hud.rule, hud.chance, names, colors)
    if key not in _BASES:
        if len(_BASES) >= 4:
            _BASES.clear()
        _BASES[key] = backdrop.build(hud.title, hud.rule, hud.chance, names, colors)
    return _BASES[key]


@lru_cache(maxsize=None)
def _knots(lane: LaneTimeline) -> tuple[tuple[float, int], ...]:
    return hero_knots(lane)


def _unit(color) -> np.ndarray:
    if isinstance(color, np.ndarray):
        return color
    return gfx.rgb01(color)


def _ms(t: float) -> int:
    return int(round(t * 1000.0))


def _span_heat(t: float, breaks_ms, n_floors: int) -> float:
    """0 just after a break, 1 at the next one. Today's pile floor glow."""
    breaks = [stamp / 1000.0 for stamp in breaks_ms]
    k = sum(stamp <= t for stamp in breaks)
    if k >= n_floors or k >= len(breaks):
        return 0.0
    start = 0.0 if k == 0 else breaks[k - 1]
    end = breaks[k]
    return float(np.clip((t - start) / max(end - start, 1e-6), 0.0, 1.0))


def _hit_heat(t: float, lane: LaneTimeline, broken: int, n_floors: int) -> float:
    """Share of the current floor's hits already landed. Today's hero floor glow."""
    if broken >= n_floors:
        return 0.0
    if lane.counts and lane.counts[0] > 32:
        return _span_heat(t, lane.breaks_ms, n_floors)
    floor = broken + 1
    on_floor = [ti for ti, landed in _knots(lane)[1:] if landed == floor]
    if not on_floor:
        return _span_heat(t, lane.breaks_ms, n_floors)
    return sum(ti <= t for ti in on_floor) / len(on_floor)


@lru_cache(maxsize=None)
def _floor_masks(width: int) -> dict[str, np.ndarray]:
    h, c = 45, 22
    dy = np.arange(h, dtype=np.float32) - c
    xs = np.arange(width, dtype=np.float32)
    edge = np.minimum(xs, width - 1 - xs)

    def line(th: float) -> np.ndarray:
        prof = np.clip(th / 2 + 0.5 - np.abs(dy), 0, 1)
        return (prof[:, None] * np.clip(edge / 4.0, 0, 1)[None, :]).astype(np.float32)

    def glow(sig: float) -> np.ndarray:
        prof = np.exp(-((dy / sig) ** 2))
        return (prof[:, None] * np.clip(edge / 28.0, 0, 1)[None, :]).astype(np.float32)

    br = np.zeros((h, width), np.float32)
    br[c - 7:c + 8, 0:2] = 1.0
    br[c - 7:c + 8, width - 2:width] = 1.0
    return {
        "thin": line(2.0),
        "thick": line(4.0),
        "core": line(1.4),
        "g1": glow(3.5),
        "g2": glow(11.0),
        "br": br,
    }


@lru_cache(maxsize=None)
def _shard_masks(length: int, n_angles: int = 16) -> tuple[np.ndarray, ...]:
    size = (length + 18) | 1
    ss = 3
    out = []
    for i in range(n_angles):
        th = math.pi * i / n_angles
        img = Image.new("L", (size * ss, size * ss), 0)
        c = size * ss / 2
        dx, dy = math.cos(th) * length * ss / 2, math.sin(th) * length * ss / 2
        nx, ny = -math.sin(th) * 2.2 * ss, math.cos(th) * 2.2 * ss
        ImageDraw.Draw(img).polygon(
            [(c - dx + nx, c - dy + ny), (c + dx + nx, c + dy + ny),
             (c + dx - nx, c + dy - ny), (c - dx - nx, c - dy - ny)], fill=255)
        small = img.resize((size, size), Image.LANCZOS)
        core = np.asarray(small, np.float32) / 255.0
        glow = np.asarray(small.filter(ImageFilter.GaussianBlur(3.5)), np.float32) / 255.0
        out.append((core + glow * 1.4).astype(np.float32))
    return tuple(out)


def _pellet_palette(shape: str, color: tuple[int, int, int]) -> tuple[tuple[int, int, int], ...]:
    look = PELLETS.get(shape, PELLETS["circle"])
    if color == C.ORANGE:
        return look.palette
    shades = (1.0, 1.15, 0.75, 1.0, 0.62)
    lifts = (0, 0, 0, 36, 0)
    built = []
    for scale, lift in zip(shades, lifts):
        built.append(tuple(max(0, min(255, int(channel * scale + lift))) for channel in color))
    return tuple(built)


@lru_cache(maxsize=None)
def _pellet_tables(shape: str, n_floors: int, box: tuple[int, int, int, int], color: tuple[int, int, int]):
    look = PELLETS.get(shape, PELLETS["circle"])
    stamps = [gfx.pellet_stamp(r, look.gloss) for r in look.radii]
    dx = np.concatenate([s.dx for s in stamps])
    dy = np.concatenate([s.dy for s in stamps])
    height = np.concatenate([s.height for s in stamps])
    offsets = np.cumsum([0] + [len(s.dx) for s in stamps])
    lum = np.concatenate([s.lum for s in stamps])
    spec = np.concatenate([s.spec for s in stamps])
    alpha = np.concatenate([s.alpha for s in stamps])
    rng = np.random.default_rng(9)
    pal = np.array(_pellet_palette(shape, color), np.float32) / 255.0
    i, j = rng.integers(0, len(pal), 64), rng.integers(0, len(pal), 64)
    w = rng.random(64)[:, None]
    tints = (pal[i] * (1 - w) + pal[j] * w) * rng.uniform(0.78, 1.12, 64)[:, None]
    field = crowd_field(n_floors, box)
    shade = field.shade.astype(np.float32)
    # Depth and stamp size belong to the slot, not its position in a frame.
    # Keep the original float64 sum, quantization and stable size/slot order.
    order = np.argsort(field.size, kind="stable")
    depth = np.clip((field.z[:, None] + height[None, :]) * 32, 0, 1023).astype(np.int16)
    geometry = (order, offsets, field.size, dx, dy, depth)
    return geometry, lum, spec, alpha, tints.astype(np.float32), shade, max(look.radii), field


@lru_cache(maxsize=None)
def _segment(color: tuple[int, int, int], filled: bool) -> gfx.Sprite:
    w, h, halo, ss = 22, 10, 10, 4
    wide, high = w + 2 * halo, h + 2 * halo
    img = Image.new("RGBA", (wide * ss, high * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    box = [halo * ss, halo * ss, (halo + w) * ss, (halo + h) * ss]
    if filled:
        hot = tuple(int(v) for v in gfx.mix(color, (255, 255, 255), 0.3))
        d.rounded_rectangle(box, radius=3 * ss, fill=hot + (255,))
    else:
        d.rounded_rectangle(box, radius=3 * ss, fill=tuple(int(v * 0.18) for v in color) + (220,),
                            outline=tuple(int(v * 0.5) for v in color) + (255,), width=ss + 1)
    small = img.resize((wide, high), Image.LANCZOS)
    sprite = gfx.from_rgba_image(small, wide / 2, high / 2)
    if not filled:
        return sprite
    g = gfx.blur(sprite.a, 4)
    pad = (g.shape[0] - high) // 2
    g = g[pad:pad + high, pad:pad + wide] * 0.85
    rgb = sprite.rgb + (1 - sprite.a)[..., None] * g[..., None] * gfx.rgb01(color)
    a = sprite.a + (1 - sprite.a) * g
    return gfx.Sprite(rgb.astype(np.float32), a.astype(np.float32), wide / 2, high / 2)


# ---------------------------------------------------------------- helpers


def _ease_out_back(u: float, k: float = 1.9) -> float:
    u = min(max(u, 0.0), 1.0) - 1.0
    return 1.0 + (k + 1.0) * u**3 + k * u**2


def _last_event(t: float, times) -> float | None:
    best = None
    for ti in times:
        if ti <= t:
            best = ti
    return best


def _pop(t: float, times, amount: float, tau: float) -> float:
    last = _last_event(t, times)
    if last is None:
        return 1.0
    age = t - last
    if age > 6 * tau:
        return 1.0
    return 1.0 + amount * math.exp(-age / tau) * (1.0 - math.exp(-age / 0.02))


def _region(canvas: np.ndarray, box) -> tuple[np.ndarray, int, int]:
    x0, y0, x1, y1 = box
    return canvas[y0:y1, x0:x1], x0, y0


def _sparks(view, ox, oy, xs, ys, gains, sizes, color) -> None:
    for x, y, g, s in zip(xs, ys, gains, sizes):
        gfx.add_mask(view, gfx.spark_mask(int(s)), color, x - ox, y - oy, float(g))


def _tier_times(lane: LaneTimeline) -> list[float]:
    """Breaks where the damage per hit changes. No ending table and no power clock."""
    out = []
    for stamp in lane.breaks_ms:
        if lane.damage_per_hit_at(stamp) != lane.damage_per_hit_at(stamp - 1):
            out.append(stamp / 1000.0)
    return out


# ---------------------------------------------------------------- floors


def _draw_floors(canvas, box, color, broken: int, n_floors: int, t: float, lane: LaneTimeline) -> None:
    if broken >= n_floors:
        return
    rgb = _unit(color)
    heat = _hit_heat(t, lane, broken, n_floors)
    if color in (C.BLUE, C.GREEN):
        heat *= 0.6
        flicker = 1.0
    else:
        flicker = 0.85 + 0.15 * math.sin(t * 47.0) * math.sin(t * 29.0 + 1.0)
    x0f, x1f = L.floor_span(box)
    width = x1f - x0f
    cx = (x0f + x1f) / 2
    m = _floor_masks(width)
    dim = rgb * 0.42
    dim_int = tuple(int(v * 255 * 0.55) for v in rgb)
    active = broken + 1
    for n in range(active + 1, n_floors + 1):
        y = L.floor_y(n, n_floors)
        gfx.add_mask(canvas, m["thin"], dim, cx, y)
        gfx.add_mask(canvas, m["g1"], rgb, cx, y, 0.09)
        gfx.add_mask(canvas, m["br"], rgb * 0.6, cx, y)
        gfx.over(canvas, gfx.text(f"{n:02d}", "num", dim_int), x0f + 17, y - 14)
    y = L.floor_y(active, n_floors)
    core = gfx.mix(rgb, WHITE, 0.35 + 0.5 * heat)
    gfx.add_mask(canvas, m["thick"], rgb, cx, y, 1.0)
    gfx.add_mask(canvas, m["core"], core, cx, y, 0.7 + 0.3 * heat)
    gfx.add_mask(canvas, m["g1"], rgb, cx, y, (0.55 + 0.3 * heat) * flicker)
    gfx.add_mask(canvas, m["g2"], rgb, cx, y, (0.25 + 0.2 * heat) * flicker)
    gfx.add_mask(canvas, m["br"], core, cx, y, 1.0)
    bright = tuple(int(v) for v in np.clip(gfx.mix(rgb, WHITE, 0.2) * 255, 0, 255))
    gfx.over(canvas, gfx.text(f"{active:02d}", "num", bright), x0f + 17, y - 14)


def _draw_shards(canvas, box, color, breaks_ms, n_floors: int, t: float, seed: int = 500,
                 pieces: bool = True, sparks: bool = True, flash: bool = True) -> None:
    rgb = _unit(color)
    x0f, x1f = L.floor_span(box)
    view, ox, oy = _region(canvas, L.inner_box(box))
    for i, stamp in enumerate(breaks_ms):
        age = t - stamp / 1000.0
        if not 0 <= age < SHARD_LIFE:
            continue
        y0 = L.floor_y(i + 1, n_floors)
        if pieces:
            _draw_pieces(view, ox, oy, rgb, age, y0, seed + i, x0f, x1f)
        if not sparks:
            continue
        b = burst(seed * 31 + i, 26, (180, 760), (-175, -5), (0.3, 0.7), 150.0)
        alive = age < b.life
        if np.any(alive):
            xs = (x0f + x1f) / 2 + b.offset + b.vx * age
            ys = y0 + b.vy * age + 0.5 * 2000 * age * age
            g = np.clip(1 - age / b.life, 0, 1) ** 1.5 * 1.1
            _sparks(view, ox, oy, xs[alive], ys[alive], g[alive], b.size[alive], gfx.mix(rgb, WHITE, 0.6))
    if not flash:
        return
    for i, stamp in enumerate(breaks_ms):
        age = t - stamp / 1000.0
        if 0 <= age < 0.4:
            _shaft_flash(canvas, box, rgb, L.floor_y(i + 1, n_floors), 0.30 * math.exp(-age / 0.07))


def _draw_pieces(view, ox, oy, color, age: float, y0: float, seed: int, x0f: int, x1f: int) -> None:
    sh = shards(seed, float(x0f), float(x1f))
    masks = _shard_masks(int(round(sh.length[0])))
    n = len(masks)
    fade = (1 - age / SHARD_LIFE) ** 1.3
    hot = gfx.mix(color, WHITE, 0.55 * math.exp(-age / 0.15))
    for k in range(len(sh.x)):
        x = sh.x[k] + sh.vx[k] * age
        y = y0 + sh.vy[k] * age + 0.5 * SHARD_G * age * age
        ang = (sh.angle[k] + sh.spin[k] * age) % math.pi
        idx = int(round(ang / math.pi * n)) % n
        gfx.add_mask(view, masks[idx], hot, x - ox, y - oy, fade)


def _shaft_flash(canvas, box, color, y_center: float, gain: float) -> None:
    if gain <= 0.004:
        return
    view, ox, oy = _region(canvas, L.inner_box(box))
    del ox
    ys = np.arange(view.shape[0], dtype=np.float32) + oy
    prof = np.exp(-np.abs(ys - y_center) / 260.0) * gain
    view += prof[:, None, None] * color[None, None, :]


# ---------------------------------------------------------------- crowd


def _half_extents(shape: str, radius: float) -> tuple[float, float]:
    if shape == "bullet":
        return radius * 19.0 / 34.0, radius * 50.0 / 34.0
    return radius, radius


@lru_cache(maxsize=512)
def _sized_sprite(shape: str, half_w_q: int, half_h_q: int, sxq: int, syq: int) -> gfx.Sprite:
    half_w = half_w_q / 10.0
    half_h = half_h_q / 10.0
    sx = sxq / 50.0
    sy = syq / 50.0
    if shape == "bullet":
        return gfx.bullet(half_w * sx, half_h * sy, (110, 172, 245))
    if shape == "boulder":
        return gfx.sphere(
            half_w * sx, half_h * sy, (78, 134, 214), gloss=0.35,
            rim=(150, 210, 255), texture=gfx.rock_texture(),
        )
    if shape == "orb":
        return gfx.sphere(half_w * sx, half_h * sy, (255, 122, 48), rim=(255, 214, 160))
    return gfx.sphere(half_w * sx, half_h * sy, (58, 138, 255), rim=(170, 232, 255))


def _sprite_for(shape: str, half_w: float, half_h: float, sx: float, sy: float) -> gfx.Sprite:
    return _sized_sprite(
        shape,
        int(round(half_w * 10.0)),
        int(round(half_h * 10.0)),
        int(round(sx * 50.0)),
        int(round(sy * 50.0)),
    )


def _impact(view, ox, oy, x, y, age, rgb, hot, broke: bool, seed: int, scale: float = 1.0) -> float:
    """Today's hit burst. Returns the pulse this contact still contributes.

    scale 1 is the hero burst. A smaller sim ball uses radius/34 so ninety
    births do not each throw a full-size shockwave.
    """
    if not 0 <= age < 0.75:
        return 0.0
    scale = max(float(scale), 0.05)
    strength = 1.4 if broke else 1.0
    gfx.add_mask(
        view, gfx.ellipse_glow(max(2.0, 150 * scale), max(2.0, 14 * scale)), hot,
        x - ox, y - oy, 1.1 * strength * math.exp(-age / 0.10),
    )
    gfx.add_mask(
        view, gfx.ellipse_glow(max(2.0, 70 * scale), max(2.0, 34 * scale)), rgb,
        x - ox, y - oy, 0.7 * strength * math.exp(-age / 0.12),
    )
    u = age / 0.45
    if u < 1:
        rx = (34 + 175 * (1 - (1 - u) ** 3)) * scale
        rx = round(rx / 3) * 3
        if rx >= 6:
            gfx.add_mask(
                view, gfx.ring_mask(rx, max(1.0, rx * 0.2), 2.6), hot, x - ox, y - oy,
                0.9 * (1 - u) ** 2 * strength,
            )
    count = 30 if broke else 16
    particles = burst(seed, count, (200, 720), (-172, -8), (0.25, 0.6))
    flying = age < particles.life
    if np.any(flying):
        xs = x + particles.vx * age * scale
        ys = y + particles.vy * age * scale + 0.5 * 1900 * (age * scale) * age
        gain = np.clip(1 - age / particles.life, 0, 1) ** 1.4 * 1.1
        _sparks(view, ox, oy, xs[flying], ys[flying], gain[flying], particles.size[flying], hot)
    return math.exp(-age / 0.12)


def _draw_crowd_sprites(canvas, box, lane: LaneTimeline, crowd, color, t: float) -> None:
    """One glowing sprite per ball. Squash is already in sx, sy."""
    rgb = _unit(color)
    hot = _hot(color)
    shape = crowd.shape
    radius = float(crowd.radius)
    half_w, half_h = _half_extents(shape, radius)
    actor = ACTORS.get(shape, ACTORS["circle"])
    bounds = L.rail_box(box) if crowd.kind == "scripted" else L.inner_box(box)
    view, ox, oy = _region(canvas, bounds)
    center = float(L.center_x(box))
    n_floors = len(lane.floor_hp)
    scale = radius / 34.0
    pulse = 0.0
    if crowd.kind == "scripted":
        breaks = set(lane.breaks_ms)
        count_now = max(1, lane.count_at(_ms(t)))
        for index in range(count_now):
            knots = scripted_knots(lane, index)
            for hit_i, (ti, floor) in enumerate(hit_knots(lane, index)[1:]):
                age = t - ti
                n_then = max(1, lane.count_at(int(round(ti * 1000.0))))
                x = ball_x(lane, index, n_then, ti, knots, box, radius, actor.drift)
                y = L.floor_y(floor, n_floors)
                broke = int(round(ti * 1000.0)) in breaks
                seed = 1000 + hit_i if count_now == 1 and index == 0 else 1000 + index * 64 + hit_i
                pulse = max(pulse, _impact(view, ox, oy, x, y, age, rgb, hot, broke, seed))
    else:
        for birth_i, (x, y, age) in enumerate(crowd.births):
            pulse = max(pulse, _impact(view, ox, oy, x, y, age, rgb, hot, False, 5000 + birth_i, scale))

    broken = lane.floor_at(_ms(t))
    floor_line = L.INNER_BOTTOM if broken >= n_floors else L.floor_y(broken + 1, n_floors)
    pool_w = max(3, int(round(80 * scale)))
    pool_h = max(2, int(round(10 * scale)))
    glow_far = max(2, int(round(150 * scale)))
    for index, (x, y, sx, sy, alpha) in enumerate(
        zip(crowd.xs, crowd.ys, crowd.sxs, crowd.sys, crowd.alpha)
    ):
        if alpha <= 0.0:
            continue
        gap = floor_line - (y + half_h * sy)
        pool = math.exp(-max(gap, 0.0) / 70.0)
        gfx.add_mask(view, gfx.ellipse_glow(pool_w, pool_h), rgb, x - ox, floor_line - oy, 0.55 * pool * alpha)
        if crowd.kind == "scripted" and index < lane.count_at(_ms(t)):
            knots = scripted_knots(lane, index)
            if knots:
                pose = pose_at(t, knots, radius, center, actor.drift, n_floors)
                speed = abs(pose.vy)
                count_now = max(1, lane.count_at(_ms(t)))
                if speed > 120:
                    for k in range(1, 5):
                        then = t - k * 0.011
                        prev = pose_at(then, knots, radius, center, actor.drift, n_floors)
                        prev_x = ball_x(lane, index, count_now, then, knots, box, radius, actor.drift)
                        gain = min(1.0, speed / 900.0) * (1 - k / 5) * alpha
                        gfx.add_mask(
                            view, gfx.glow_mask(max(2.0, half_w * 1.1)), rgb,
                            prev_x - ox, prev.y - oy, 0.30 * gain,
                        )
                        ghost = _sprite_for(shape, half_w, half_h, 1.0, 1.0)
                        gfx.over(view, ghost, prev_x - ox, prev.y - oy, 0.16 * gain)
        gfx.add_mask(view, gfx.glow_mask(glow_far), rgb, x - ox, y - oy, (0.30 + 0.40 * pulse) * alpha)
        gfx.add_mask(
            view, gfx.glow_mask(max(2.0, half_h * 2.0), 1.6), rgb, x - ox, y - oy,
            (0.42 + 0.4 * pulse) * alpha,
        )
        gfx.add_mask(
            view, gfx.glow_mask(max(2.0, half_h * 1.3)), hot, x - ox, y - oy,
            (0.12 + 0.35 * pulse) * alpha,
        )
        gfx.over(view, _sprite_for(shape, half_w, half_h, float(sx), float(sy)), x - ox, y - oy, float(alpha))


@njit(cache=True)
def _depth_pass(wide, high, px, py, visible, order, offsets, sizes, dx, dy, depth):
    # One packed record per covered pixel. Equal depth goes to the last
    # stamp, exactly as in the previous maximum over (depth, visit index).
    buf = np.full(wide * high, -1, np.int64)
    for slot in order:
        if slot >= px.size or not visible[slot]:
            continue
        k = sizes[slot]
        for q in range(offsets[k], offsets[k + 1]):
            x, y = px[slot] + dx[q], py[slot] + dy[q]
            if 0 <= x < wide and 0 <= y < high:
                i = y * wide + x
                z = int(depth[slot, q])
                if z >= (buf[i] >> 48):
                    buf[i] = (z << 48) | (slot << 16) | q
    return buf


@njit(cache=True)
def _blend_pellets(canvas, ix, iy, wide, hit, p, q, ao, lift, shade, tints, tone,
                   lum, spec, alpha, highlight):
    for i in range(hit.size):
        slot, sample = p[i], q[i]
        x, y = ix + hit[i] % wide, iy + hit[i] // wide
        light = lum[sample] * ao[i] * shade[slot] * (np.float32(1) + np.float32(0.25) * lift[slot])
        a = alpha[sample]
        for channel in range(3):
            color = tints[tone[slot], channel] * light + spec[sample] * highlight[channel]
            canvas[y, x, channel] = canvas[y, x, channel] * (np.float32(1) - a) + color * a


_SPECULAR = np.array([1.0, 0.93, 0.82], np.float32)


def _stamp_pellets(canvas, box, shape, xs, ys, visible, n_floors, color, top):
    geometry, lum, spec, alpha, tints, shade, rmax, field = _pellet_tables(
        shape, n_floors, tuple(box), color)
    ix0, iy0, ix1, iy1 = L.inner_box(box)
    wide, high = ix1 - ix0, iy1 - iy0
    px = np.rint(xs - ix0).astype(np.int64)
    py = np.rint(ys - iy0).astype(np.int64)
    buf = _depth_pass(wide, high, px, py, visible, *geometry)
    hit = np.flatnonzero(buf >= 0)
    won = buf[hit]
    depth = (won >> 48).astype(np.float32) / 32.0
    p = (won >> 16) & 0xffffffff
    q = won & 0xffff
    lift = np.clip((top - ys) / 90.0, 0.0, 1.0).astype(np.float32)
    ao = 0.55 + 0.45 * np.clip(depth / (10.0 + rmax), 0, 1) ** 0.9
    ao = ao + (1.0 - ao) * 0.6 * lift[p]
    _blend_pellets(canvas, ix0, iy0, wide, hit, p, q, ao, lift, shade, tints, field.tone,
                   lum, spec, alpha, _SPECULAR)


def _draw_crowd_pellets(canvas, box, lane: LaneTimeline, crowd, color, t: float, duration_s: float) -> None:
    """Pellet stamps plus the pile's spark streams. Dead slots are skipped."""
    rgb = _unit(color)
    hot = _hot(color)
    n_floors = len(lane.floor_hp)
    visible = crowd.alpha > 0.0
    if not np.any(visible):
        return
    ys = crowd.ys
    top, surface = map(float, np.percentile(ys[visible], [8, 94]))
    view, ox, oy = _region(canvas, L.inner_box(box))
    cx = L.center_x(box)
    glow_w = min(230, max(40, int((box[2] - box[0]) * 0.55)))
    gfx.add_mask(view, gfx.ellipse_glow(glow_w, 120), rgb, cx - ox, (surface + top) / 2 - oy, 0.17)
    _stamp_pellets(canvas, box, crowd.shape, crowd.xs, ys, visible, n_floors, color, top)
    broken = lane.floor_at(_ms(t))
    finished = broken >= n_floors
    heat = 0.0 if finished else _span_heat(t, lane.breaks_ms, n_floors)
    if not finished:
        span = L.floor_span(box)
        masks = _floor_masks(span[1] - span[0])
        gfx.add_mask(view, masks["g2"], rgb, cx - ox, surface - 6 - oy, 0.22 + 0.25 * heat)

    left = L.inner_box(box)[0] + 6.0
    width = crowd_field(n_floors, tuple(box)).width
    stream = spark_stream(11, 26.0, (260, 640), (-125, -55), (0.22, 0.5), float(duration_s))
    age = t - stream.birth
    flying = (age >= 0) & (age < stream.life)
    if np.any(flying):
        a = age[flying]
        sx = left + stream.x0[flying] * width + stream.vx[flying] * a
        sy = top + stream.vy[flying] * a + 0.5 * 2200 * a * a
        g = np.clip(1 - a / stream.life[flying], 0, 1) ** 1.5 * 0.9
        _sparks(view, ox, oy, sx, sy, g, stream.size[flying], hot)
        _sparks(
            view, ox, oy, sx - stream.vx[flying] * 0.014, sy - (stream.vy[flying] + 2200 * a) * 0.014,
            g * 0.45, np.zeros_like(stream.size[flying]), hot,
        )
    if not finished:
        stream = spark_stream(12, 44.0, (40, 240), (35, 145), (0.3, 0.7), float(duration_s))
        age = t - stream.birth
        flying = (age >= 0) & (age < stream.life) & (stream.gate < 0.1 + 0.9 * heat)
        if np.any(flying):
            a = age[flying]
            line = L.floor_y(broken + 1, n_floors)
            sx = left + stream.x0[flying] * width + stream.vx[flying] * a
            sy = line + 3 + stream.vy[flying] * a + 0.5 * 1500 * a * a
            g = np.clip(1 - a / stream.life[flying], 0, 1) ** 1.3 * 0.8
            _sparks(view, ox, oy, sx, sy, g, stream.size[flying], hot)


def _draw_weight(canvas, box, crowd, label: str) -> None:
    if crowd.radius <= PELLET_RADIUS + 1e-6:
        shown = crowd.alpha > 0.0
        if not np.any(shown):
            return
        gfx.over(
            canvas,
            gfx.text(label, "num", C.WHITE),
            L.center_x(box),
            float(crowd.ys[shown].min()) - 18.0,
        )
        return
    sprite = gfx.text(label, "num", C.WHITE)
    for x, y, alpha in zip(crowd.xs, crowd.ys, crowd.alpha):
        if alpha <= 0.0:
            continue
        gfx.over(canvas, sprite, float(x), float(y) + crowd.radius + 14.0, float(alpha))


# ---------------------------------------------------------------- HUD


def _draw_pill(canvas, box, lane_hud: LaneHud, lane: LaneTimeline, color, t: float) -> None:
    n_floors = len(lane.floor_hp)
    broken = lane.floor_at(_ms(t))
    if broken >= n_floors:
        return
    text = lane_hud.floor_hp_texts[broken]
    if text == "0":
        return
    y = L.floor_y(broken + 1, n_floors) + 25
    cx = L.center_x(box)
    if lane.counts and lane.counts[0] <= 32:
        hits = [ti for ti, _floor in _knots(lane)[1:]]
        scale = _pop(t, hits, 0.38, 0.09)
    else:
        breaks = [stamp / 1000.0 for stamp in lane.breaks_ms]
        last = _last_event(t, breaks)
        scale = 1.0
        if last is not None and t - last < WIN_POP_S:
            scale = 0.6 + 0.4 * _ease_out_back((t - last) / 0.25)
    pill_w = 390 if box[2] - box[0] >= 400 else box[2] - box[0] - 16
    gfx.over(canvas, gfx.fit(gfx.scaled(gfx.pill(f"{text} HP", color), scale), pill_w), cx, y)


def _draw_detail(canvas, box, lane_hud: LaneHud, color, t: float, lane: LaneTimeline) -> None:
    """Damage or badge line. White type, lane-coloured glow, pop when the damage changes."""
    cx = L.center_x(box)
    detail_w = 480 if box[2] - box[0] >= 400 else box[2] - box[0] - 8
    if lane_hud.formula:
        formula = gfx.text(lane_hud.formula, "damage", color, glow=0.35, glow_radius=7)
        gfx.over(canvas, gfx.fit(formula, detail_w), cx, L.DAMAGE_Y - 9)
        detail = gfx.text(lane_hud.detail, "chance", C.WHITE, glow=0.25, glow_radius=7, glow_color=color)
        gfx.over(canvas, gfx.fit(detail, detail_w), cx, L.DAMAGE_Y + 21)
        return
    tiers = _tier_times(lane)
    scale = _pop(t, tiers, 0.55, 0.16)
    if scale > 1.01:
        boost = (scale - 1) / 0.55
        sprite = gfx.text(lane_hud.detail, "damage", C.WHITE, glow=0.9, glow_radius=10, glow_color=color)
        gfx.over(canvas, gfx.fit(gfx.scaled(sprite, scale), detail_w), cx, L.DAMAGE_Y)
        gfx.add_mask(canvas, gfx.ellipse_glow(160, 26), _unit(color), cx, L.DAMAGE_Y, 0.35 * boost)
    else:
        sprite = gfx.text(lane_hud.detail, "damage", C.WHITE, glow=0.25, glow_radius=8, glow_color=color)
        gfx.over(canvas, gfx.fit(sprite, detail_w), cx, L.DAMAGE_Y)


def _draw_place(canvas, box, lane_hud: LaneHud, color) -> None:
    if not lane_hud.place:
        return
    sprite = gfx.text(lane_hud.place, "hp", color, glow=0.45, glow_radius=8)
    gfx.over(canvas, gfx.fit(sprite, box[2] - box[0] - 28), L.center_x(box), L.PLACE_Y)


@lru_cache(maxsize=128)
def _progress_segment(color, filled: bool, width: int) -> gfx.Sprite:
    piece = _segment(color, filled)
    return piece if width == 22 else gfx.scaled(piece, width / 22)


def _draw_progress(canvas, box, lane_hud: LaneHud, lane: LaneTimeline, color, t: float) -> None:
    n_floors = len(lane.floor_hp)
    broken = lane.floor_at(_ms(t))
    times = [stamp / 1000.0 for stamp in lane.breaks_ms]
    scale = _pop(t, times, 0.22, 0.12)
    cx = L.center_x(box)
    sprite = gfx.text(lane_hud.floor_text, "progress", color, glow=0.45, glow_radius=10)
    sprite = gfx.fit(sprite, box[2] - box[0] - 8)
    gfx.over(canvas, gfx.scaled(sprite, scale), cx, L.PROGRESS_Y)
    last = _last_event(t, times)
    flash = math.exp(-(t - last) / 0.15) if last is not None else 0.0
    seg_w, gap = L.bar_segments(box, n_floors)
    total = n_floors * seg_w + (n_floors - 1) * gap
    x0 = cx - total / 2 + seg_w / 2
    filled = _progress_segment(color, True, seg_w)
    empty = _progress_segment(color, False, seg_w)
    for i in range(n_floors):
        sx = x0 + i * (seg_w + gap)
        piece = filled if i < broken else empty
        gfx.over(canvas, piece, sx, L.BAR_Y)
        if i == broken - 1 and flash > 0.02:
            gfx.add_mask(canvas, gfx.ellipse_glow(22, 10), WHITE, sx, L.BAR_Y, 0.9 * flash)


def _draw_card(canvas, t: float, card: Card, race: Race, timeline: Timeline) -> None:
    winner = timeline.order()[0]
    reveal_lane = timeline.order()[-1] if race.natural_finish else winner
    age = max(0.0, t - timeline.finish_ms(reveal_lane) / 1000)
    color = lane_rgb(race.lanes[winner - 1].color, winner)
    c01 = gfx.rgb01(color)
    win_y, result_y = (1355, 1440) if race.natural_finish else (L.WIN_Y, L.MARGIN_Y)
    if race.natural_finish:
        plate = canvas[1270:1500, 140:940]
        plate *= 1.0 - 0.82 * min(1.0, age / 0.18)
    streak = 0.18 + 0.7 * math.exp(-age / 0.22)
    width = 120 + 480 * min(1.0, age / 0.25)
    gfx.add_mask(canvas, gfx.ellipse_glow(width, 46), c01, center_frame(), win_y, streak)
    sprite = gfx.text(card.headline, "win", color, glow=0.7, glow_radius=18, shadow=0.8)
    fit = min(1.0, (760.0 if race.natural_finish else 980.0) / sprite.w)
    scale = fit * (0.55 + 0.45 * _ease_out_back(age / WIN_POP_S))
    alpha = min(1.0, age / 0.06)
    gfx.over(canvas, gfx.scaled(sprite, scale), center_frame(), win_y, alpha)
    flash = math.exp(-age / 0.08)
    if flash > 0.02:
        white = gfx.text(card.headline, "win", C.WHITE)
        gfx.over(canvas, gfx.scaled(white, scale), center_frame(), win_y, 0.8 * flash * alpha)
    if card.margin:
        u = min(1.0, max(0.0, (age - 0.12) / 0.22))
        if u > 0:
            ease = 1 - (1 - u) ** 3
            margin_y = result_y + 16 * (1 - ease)
            margin = gfx.text(card.margin, "margin", (214, 222, 236), tracking=4.0, glow=0.25,
                              glow_radius=8, glow_color=color)
            gfx.over(canvas, margin, center_frame(), margin_y, ease)
            if card.subline:
                sub = gfx.text(card.subline, "margin", (214, 222, 236), tracking=4.0, glow=0.25,
                               glow_radius=8, glow_color=color)
                gfx.over(canvas, sub, center_frame(), margin_y + 36, ease)


# ---------------------------------------------------------------- frame


@njit(cache=True)
def _quantize(src, dst):
    # One pass over the float32 image. Preserve truncation and saturation.
    for i in range(src.size):
        v = src[i] * np.float32(255)
        dst[i] = min(np.float32(255), max(np.float32(0), v))


def _to_rgb(canvas: np.ndarray, shake: tuple[float, float]) -> np.ndarray:
    out = np.empty(canvas.shape, np.uint8)
    _quantize(canvas.ravel(), out.ravel())
    dx, dy = int(round(shake[0])), int(round(shake[1]))
    if dx or dy:
        shifted = np.empty_like(out)
        shifted[...] = BG_EDGE
        h, w = out.shape[:2]
        sy0, sy1 = max(0, -dy), min(h, h - dy)
        sx0, sx1 = max(0, -dx), min(w, w - dx)
        shifted[sy0 + dy:sy1 + dy, sx0 + dx:sx1 + dx] = out[sy0:sy1, sx0:sx1]
        out = shifted
    return out


def render_frame(race: Race, timeline: Timeline, frame_index: int, clock: TimeMap) -> Image.Image:
    return Image.fromarray(render_rgb(race, timeline, frame_index, clock), "RGB")


def render_rgb(race: Race, timeline: Timeline, frame_index: int, clock: TimeMap) -> np.ndarray:
    race_ms = clock.race_ms(frame_index)
    hud = hud_frame(race, timeline, race_ms, clock.in_slowmo(frame_index))
    t = race_ms / 1000
    canvas = _base(hud, race).copy()
    boxes = shafts(len(race.lanes))
    for number, (box, spec) in enumerate(zip(boxes, race.lanes), start=1):
        lane = timeline.lanes[number - 1]
        color = lane_rgb(spec.color, number)
        n_floors = len(lane.floor_hp)
        _draw_floors(canvas, box, color, lane.floor_at(race_ms), n_floors, t, lane)
        crowd = crowd_at(lane, box, t, shape=spec.shape, seed=20261115 + number)
        pellet = bool(crowd.xs.size) and crowd.radius <= PELLET_RADIUS + 1e-6
        if pellet:
            # Pieces fall under the pellets. Sparks and the shaft flash sit on top.
            _draw_shards(canvas, box, color, lane.breaks_ms, n_floors, t, seed=500 + number,
                         sparks=False, flash=False)
            _draw_crowd_pellets(canvas, box, lane, crowd, color, t, race.length_s)
            _draw_shards(canvas, box, color, lane.breaks_ms, n_floors, t, seed=500 + number,
                         pieces=False)
        else:
            if crowd.xs.size:
                _draw_crowd_sprites(canvas, box, lane, crowd, color, t)
            _draw_shards(canvas, box, color, lane.breaks_ms, n_floors, t, seed=500 + number)
        label = weight_label(crowd.damage)
        if label and crowd.xs.size:
            _draw_weight(canvas, box, crowd, label)
        _draw_pill(canvas, box, hud.lanes[number - 1], lane, color, t)
        _draw_detail(canvas, box, hud.lanes[number - 1], color, t, lane)
        _draw_place(canvas, box, hud.lanes[number - 1], color)
        _draw_progress(canvas, box, hud.lanes[number - 1], lane, color, t)
    if hud.bubble:
        gfx.over(canvas, gfx.fit(gfx.text(hud.bubble, "chance", (150, 160, 180)), 1020),
                 center_frame(), L.bubble_y(len(race.lanes)))
    if hud.card:
        _draw_card(canvas, t, hud.card, race, timeline)
    return _to_rgb(canvas, camera_shake(t, timeline))
