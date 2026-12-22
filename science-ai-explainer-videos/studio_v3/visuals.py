"""Coupled 3Blue1Brown + viral + AI visual primitives for studio_v3."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from typing import Any

import manimgx as m
import numpy as np

DEFAULT_CYCLE_COLORS: tuple[str, ...] = (
    "#4CC9F0",  # cyan
    "#FFD166",  # gold
    "#B388FF",  # violet
    "#52D1A0",  # mint
    "#FF5964",  # coral
    "#FF6B9A",  # pink
)


def _as_point3(pt: Sequence[float] | np.ndarray) -> np.ndarray:
    arr = np.asarray(pt, dtype=float)
    if arr.shape[0] == 2:
        return np.array([arr[0], arr[1], 0.0], dtype=float)
    return arr[:3].astype(float)


def _hsv_to_rgb_np(h: np.ndarray, s: np.ndarray, v: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vectorized HSV -> RGB conversion for arrays in [0, 1]."""
    h6 = (h % 1.0) * 6.0
    i = np.floor(h6).astype(int) % 6
    f = h6 - np.floor(h6)
    p = v * (1.0 - s)
    q = v * (1.0 - f * s)
    t = v * (1.0 - (1.0 - f) * s)

    r = np.choose(i, [v, q, p, p, t, v])
    g = np.choose(i, [t, v, v, q, p, p])
    b = np.choose(i, [p, p, t, v, v, q])
    return r, g, b


def glow(
    mob: m.Mobject,
    color: str | None = None,
    layers: int = 3,
    spread: float = 10.0,
    opacity: float = 0.16,
) -> m.VGroup:
    """Wrap `mob` with layered optical bloom strokes behind it."""
    glow_color = color if color is not None else mob.get_color()
    base_sw = float(getattr(mob, "stroke_width", 2.0) or 2.0)
    halos = m.VGroup()
    n_layers = max(1, int(layers))

    for idx in range(n_layers, 0, -1):
        frac = idx / n_layers
        halo = mob.copy()
        halo.set_fill(opacity=0.0)
        halo.set_stroke(
            color=glow_color,
            width=base_sw + float(spread) * frac,
            opacity=max(0.01, float(opacity) / (idx ** 1.1)),
        )
        halos.add(halo)

    return m.VGroup(halos, mob)


def PhasorChain(
    terms_fn: Callable[[float], Sequence[complex | tuple[float, float]]],
    tracker: m.ValueTracker,
    origin: np.ndarray = m.ORIGIN,
    colors: Sequence[str] | None = None,
    scale: float = 1.0,
) -> m.Mobject:
    """Tip-to-tail rotating/scaling phasor chain with glowing sum tip."""
    palette = tuple(colors) if colors else DEFAULT_CYCLE_COLORS
    origin_pt = _as_point3(origin)

    def _build() -> m.VGroup:
        terms = terms_fn(float(tracker.get_value()))
        grp = m.VGroup()
        cur = origin_pt.copy()

        for i, term in enumerate(terms):
            if isinstance(term, complex):
                dx, dy = term.real, term.imag
            else:
                dx, dy = float(term[0]), float(term[1])
            nxt = cur + np.array([dx * scale, dy * scale, 0.0], dtype=float)
            col = palette[i % len(palette)]
            seg_len = float(np.linalg.norm(nxt - cur))
            if seg_len > 1e-4:
                arrow = m.Arrow(
                    cur,
                    nxt,
                    buff=0.0,
                    color=col,
                    stroke_width=3.0,
                    max_tip_length_to_length_ratio=min(0.28, 0.18 / max(seg_len, 0.15)),
                )
                grp.add(arrow)
            cur = nxt

        tip_glow = m.Dot(cur, radius=0.11, color="#FFD166", fill_opacity=0.25)
        tip_dot = m.Dot(cur, radius=0.055, color="#FFD166", fill_opacity=1.0)
        grp.add(tip_glow, tip_dot)
        return grp

    return m.always_redraw(_build)


def SplitDomainCodomain(
    warp_fn: Callable[[complex, float], complex],
    tracker: m.ValueTracker,
    layout: str = "horizontal",
    size: float = 3.0,
    color_x: str = "#4CC9F0",
    color_y: str = "#B388FF",
) -> m.VGroup:
    """Linked input domain grid and smoothly warped output codomain grid."""
    if layout == "vertical":
        dom_center = np.array([0.0, size * 0.62, 0.0])
        cod_center = np.array([0.0, -size * 0.62, 0.0])
    else:
        dom_center = np.array([-size * 0.68, 0.0, 0.0])
        cod_center = np.array([size * 0.68, 0.0, 0.0])

    half = size * 0.5
    grid_vals = np.linspace(-1.0, 1.0, 7)
    samples = np.linspace(-1.0, 1.0, 29)
    scale = half * 0.92

    # Static input domain plane
    domain = m.VGroup()
    dom_frame = m.Square(side_length=size, stroke_color="#3A4252", stroke_width=1.4)
    dom_frame.move_to(dom_center)
    domain.add(dom_frame)

    for y in grid_vals:
        pts = [dom_center + np.array([x * scale, y * scale, 0.0]) for x in samples]
        curve = m.VMobject(stroke_color=color_x, stroke_width=1.6, stroke_opacity=0.85)
        curve.set_points_as_corners(pts)
        domain.add(curve)

    for x in grid_vals:
        pts = [dom_center + np.array([x * scale, y * scale, 0.0]) for y in samples]
        curve = m.VMobject(stroke_color=color_y, stroke_width=1.6, stroke_opacity=0.85)
        curve.set_points_as_corners(pts)
        domain.add(curve)

    # Dynamic warped output codomain plane
    def _build_codomain() -> m.VGroup:
        t = float(tracker.get_value())
        cod = m.VGroup()
        cod_frame = m.Square(side_length=size, stroke_color="#3A4252", stroke_width=1.4)
        cod_frame.move_to(cod_center)
        cod.add(cod_frame)

        max_r = half * 1.15

        def _map_pt(z: complex) -> np.ndarray:
            w = complex(warp_fn(z, t))
            vx, vy = w.real * scale, w.imag * scale
            r = float(np.hypot(vx, vy))
            if not np.isfinite(r):
                return cod_center.copy()
            if r > max_r:
                vx *= max_r / r
                vy *= max_r / r
            return cod_center + np.array([vx, vy, 0.0], dtype=float)

        for y in grid_vals:
            pts = [_map_pt(complex(float(x), float(y))) for x in samples]
            curve = m.VMobject(stroke_color=color_x, stroke_width=1.8, stroke_opacity=0.92)
            curve.set_points_as_corners(pts)
            cod.add(curve)

        for x in grid_vals:
            pts = [_map_pt(complex(float(x), float(y))) for y in samples]
            curve = m.VMobject(stroke_color=color_y, stroke_width=1.8, stroke_opacity=0.92)
            curve.set_points_as_corners(pts)
            cod.add(curve)

        return cod

    codomain = m.always_redraw(_build_codomain)
    return m.VGroup(domain, codomain)


def DomainColorField(
    complex_fn: Callable[[np.ndarray], np.ndarray],
    bounds: tuple[float, float, float, float] = (-2.0, 2.0, -2.0, 2.0),
    resolution: int = 96,
    width: float = 4.0,
) -> m.ImageMobject:
    """Fast NumPy phase-hue / magnitude-brightness complex domain coloring ImageMobject."""
    xmin, xmax, ymin, ymax = bounds
    res = max(8, int(resolution))
    xs = np.linspace(xmin, xmax, res)
    ys = np.linspace(ymax, ymin, res)  # top-to-bottom for image rows
    X, Y = np.meshgrid(xs, ys)
    Z = X + 1j * Y

    with np.errstate(all="ignore"):
        W = np.asarray(complex_fn(Z), dtype=np.complex128)

    mag = np.abs(W)
    mag = np.where(np.isfinite(mag), mag, 1e6)
    phase = np.angle(W)
    phase = np.where(np.isfinite(phase), phase, 0.0)

    hue = (phase / (2.0 * np.pi)) % 1.0
    # Smooth magnitude mapping with gentle log-ring contours
    log_mag = np.log2(np.maximum(mag, 1e-9))
    ring = 0.88 + 0.12 * np.cos(2.0 * np.pi * log_mag)
    val = np.clip((2.0 / np.pi) * np.arctan(mag) * ring, 0.05, 1.0)
    sat = np.clip(1.0 - 0.35 * np.exp(-mag * 1.8), 0.25, 1.0)

    r, g, b = _hsv_to_rgb_np(hue, sat, val)
    rgba = np.empty((res, res, 4), dtype=np.uint8)
    rgba[..., 0] = np.clip(r * 255.0, 0, 255).astype(np.uint8)
    rgba[..., 1] = np.clip(g * 255.0, 0, 255).astype(np.uint8)
    rgba[..., 2] = np.clip(b * 255.0, 0, 255).astype(np.uint8)
    rgba[..., 3] = 255

    img = m.ImageMobject(rgba)
    if img.width > 0:
        img.scale(float(width) / float(img.width))
    return img


def SpiralLattice(
    n_points: int,
    highlight_fn: Callable[[int], bool],
    tracker: m.ValueTracker,
    radius: float = 2.6,
    base_color: str = "#3A4252",
    hi_color: str = "#4CC9F0",
) -> m.Mobject:
    """High-density glowing spiral lattice (Ulam / golden-angle primes or feature grid)."""
    n_total = max(1, int(n_points))
    golden_angle = np.pi * (3.0 - np.sqrt(5.0))
    coords: list[np.ndarray] = []
    highlighted: list[bool] = []

    for k in range(1, n_total + 1):
        r = radius * np.sqrt(k / n_total)
        theta = k * golden_angle
        coords.append(np.array([r * np.cos(theta), r * np.sin(theta), 0.0], dtype=float))
        highlighted.append(bool(highlight_fn(k)))

    def _build() -> m.VGroup:
        t = float(tracker.get_value())
        frac = float(np.clip(t, 0.0, 1.0))
        visible = max(1, int(round(frac * n_total)))
        grp = m.VGroup()
        for idx in range(visible):
            is_hi = highlighted[idx]
            dot = m.Dot(
                coords[idx],
                radius=0.055 if is_hi else 0.028,
                color=hi_color if is_hi else base_color,
                fill_opacity=0.95 if is_hi else 0.45,
            )
            grp.add(dot)
        return grp

    return m.always_redraw(_build)


def ParticleField(
    positions_fn: Callable[[float], np.ndarray | Sequence[Sequence[float]]],
    tracker: m.ValueTracker,
    color: str = "#4CC9F0",
    dot_radius: float = 0.045,
) -> m.Mobject:
    """Smooth glowing particle swarm driven by `positions_fn(t)`."""

    def _build() -> m.VGroup:
        raw = np.asarray(positions_fn(float(tracker.get_value())), dtype=float)
        grp = m.VGroup()
        if raw.size == 0:
            return grp
        if raw.ndim == 1:
            raw = raw.reshape(1, -1)
        for row in raw:
            pt = _as_point3(row)
            grp.add(m.Dot(pt, radius=dot_radius, color=color, fill_opacity=0.92))
        return grp

    return m.always_redraw(_build)


def Surface3DOrbit(
    fn: Callable[[float, float], float],
    yaw_tracker: m.ValueTracker,
    pitch_tracker: m.ValueTracker,
    radius: float = 2.2,
    grid: int = 10,
    color_a: str = "#4CC9F0",
    color_b: str = "#B388FF",
) -> m.Mobject:
    """Perspective-projected 3D wireframe surface with live yaw/pitch orbit."""
    n_grid = max(3, int(grid))
    us = np.linspace(-1.0, 1.0, n_grid)
    vs = np.linspace(-1.0, 1.0, n_grid)

    # Pre-sample surface (u, v, z)
    surf = np.empty((n_grid, n_grid, 3), dtype=float)
    for i, u in enumerate(us):
        for j, v in enumerate(vs):
            surf[i, j, 0] = float(u)
            surf[i, j, 1] = float(v)
            surf[i, j, 2] = float(fn(float(u), float(v)))

    def _project(pts: np.ndarray, yaw: float, pitch: float) -> np.ndarray:
        cy, sy = np.cos(yaw), np.sin(yaw)
        cp, sp = np.cos(pitch), np.sin(pitch)
        x = pts[..., 0]
        y = pts[..., 1]
        z = pts[..., 2]

        # Rotate around Z (yaw)
        x1 = x * cy - y * sy
        y1 = x * sy + y * cy
        z1 = z

        # Rotate around X (pitch)
        y2 = y1 * cp - z1 * sp
        z2 = y1 * sp + z1 * cp

        cam_d = 4.2
        persp = cam_d / np.maximum(cam_d - z2, 0.8)
        px = x1 * persp * (radius * 0.62)
        py = y2 * persp * (radius * 0.62)
        out = np.zeros_like(pts)
        out[..., 0] = px
        out[..., 1] = py
        return out

    def _build() -> m.VGroup:
        yaw = float(yaw_tracker.get_value())
        pitch = float(pitch_tracker.get_value())
        proj = _project(surf, yaw, pitch)
        grp = m.VGroup()

        for i in range(n_grid):
            curve = m.VMobject(stroke_color=color_a, stroke_width=1.7, stroke_opacity=0.88)
            curve.set_points_as_corners([proj[i, j] for j in range(n_grid)])
            grp.add(curve)

        for j in range(n_grid):
            curve = m.VMobject(stroke_color=color_b, stroke_width=1.7, stroke_opacity=0.88)
            curve.set_points_as_corners([proj[i, j] for i in range(n_grid)])
            grp.add(curve)

        return grp

    return m.always_redraw(_build)


def VectorFieldFlow(
    field_fn: Callable[[float, float, float], tuple[float, float]],
    tracker: m.ValueTracker,
    bounds: tuple[float, float, float, float] = (-3.0, 3.0, -2.0, 2.0),
    step: float = 0.8,
    color: str = "#4CC9F0",
) -> m.Mobject:
    """Animated 2D vector field of smoothly scaled arrows."""
    xmin, xmax, ymin, ymax = bounds
    xs = np.arange(xmin, xmax + 1e-6, step)
    ys = np.arange(ymin, ymax + 1e-6, step)
    max_len = step * 0.68

    def _build() -> m.VGroup:
        t = float(tracker.get_value())
        grp = m.VGroup()
        for x in xs:
            for y in ys:
                vx, vy = field_fn(float(x), float(y), t)
                mag = float(np.hypot(vx, vy))
                if not np.isfinite(mag) or mag < 1e-4:
                    continue
                length = min(max_len, 0.35 * mag)
                ux, uy = (vx / mag) * length, (vy / mag) * length
                start = np.array([float(x) - 0.5 * ux, float(y) - 0.5 * uy, 0.0])
                end = np.array([float(x) + 0.5 * ux, float(y) + 0.5 * uy, 0.0])
                arr = m.Arrow(
                    start,
                    end,
                    buff=0.0,
                    color=color,
                    stroke_width=2.0,
                    max_tip_length_to_length_ratio=0.32,
                )
                grp.add(arr)
        return grp

    return m.always_redraw(_build)


def LiveCounter(
    tracker: m.ValueTracker,
    prefix: str = "",
    suffix: str = "",
    decimals: int = 0,
    color: str = "#FFD166",
    font_size: int = 48,
) -> m.Mobject:
    """Crisp 60 FPS ticking numeric readout bound to a ValueTracker."""
    dec = max(0, int(decimals))

    def _build() -> m.Text:
        val = float(tracker.get_value())
        num_str = f"{int(round(val))}" if dec == 0 else f"{val:.{dec}f}"
        return m.Text(f"{prefix}{num_str}{suffix}", font_size=font_size, color=color)

    return m.always_redraw(_build)


def MatrixHeatmap(
    values_fn: Callable[[float], np.ndarray],
    tracker: m.ValueTracker,
    rows: int = 4,
    cols: int = 4,
    cell_size: float = 0.45,
    pos_color: str = "#4CC9F0",
    neg_color: str = "#FF5964",
) -> m.Mobject:
    """Animated glowing matrix / attention-weight heatmap grid."""
    n_rows = max(1, int(rows))
    n_cols = max(1, int(cols))

    def _build() -> m.VGroup:
        mat = np.asarray(values_fn(float(tracker.get_value())), dtype=float)
        grp = m.VGroup()
        x0 = -(n_cols - 1) * cell_size * 0.5
        y0 = (n_rows - 1) * cell_size * 0.5

        for r in range(n_rows):
            for c in range(n_cols):
                val = float(mat[r, c]) if (r < mat.shape[0] and c < mat.shape[1]) else 0.0
                if not np.isfinite(val):
                    val = 0.0
                col = pos_color if val >= 0.0 else neg_color
                alpha = float(np.clip(abs(val), 0.06, 0.92))
                sq = m.Square(
                    side_length=cell_size * 0.92,
                    fill_color=col,
                    fill_opacity=alpha,
                    stroke_color="#3A4252",
                    stroke_width=1.0,
                )
                sq.move_to(np.array([x0 + c * cell_size, y0 - r * cell_size, 0.0]))
                grp.add(sq)
        return grp

    return m.always_redraw(_build)


def ProbabilityBars(
    probs_fn: Callable[[float], Sequence[float]],
    labels: Sequence[str],
    tracker: m.ValueTracker,
    width: float = 4.5,
    max_height: float = 2.2,
    colors: Sequence[str] | None = None,
) -> m.Mobject:
    """Smoothly morphing probability/softmax distribution bars with live labels."""
    palette = tuple(colors) if colors else DEFAULT_CYCLE_COLORS
    lbls = list(labels)

    def _build() -> m.VGroup:
        probs = [float(p) for p in probs_fn(float(tracker.get_value()))]
        n = max(1, len(probs))
        slot_w = float(width) / n
        bar_w = slot_w * 0.62
        x_start = -float(width) * 0.5 + slot_w * 0.5
        base_y = -float(max_height) * 0.5

        grp = m.VGroup()
        baseline = m.Line(
            np.array([-width * 0.52, base_y, 0.0]),
            np.array([width * 0.52, base_y, 0.0]),
            stroke_color="#6C7A89",
            stroke_width=1.5,
        )
        grp.add(baseline)

        for i, p in enumerate(probs):
            clamped = float(np.clip(p, 0.0, 1.0)) if np.isfinite(p) else 0.0
            h = max(0.04, clamped * float(max_height))
            col = palette[i % len(palette)]
            cx = x_start + i * slot_w

            bar = m.Rectangle(
                width=bar_w,
                height=h,
                fill_color=col,
                fill_opacity=0.88,
                stroke_color=col,
                stroke_width=1.5,
            )
            bar.move_to(np.array([cx, base_y + h * 0.5, 0.0]))
            grp.add(bar)

            if i < len(lbls):
                lbl = m.Text(str(lbls[i]), font_size=22, color="#E6ECF5")
                lbl.move_to(np.array([cx, base_y - 0.28, 0.0]))
                grp.add(lbl)

            pct = m.Text(f"{clamped * 100.0:.0f}%", font_size=20, color=col)
            pct.move_to(np.array([cx, base_y + h + 0.22, 0.0]))
            grp.add(pct)

        return grp

    return m.always_redraw(_build)


def EquationMorph(
    src_tex: m.Mobject,
    dst_tex: m.Mobject,
    color_map: dict[str, str] | None = None,
) -> m.Animation:
    """Apply `color_map` to matching TeX substrings and return `TransformMatchingTex`."""
    if color_map:
        for tex_obj in (src_tex, dst_tex):
            if hasattr(tex_obj, "set_color_by_tex"):
                for token, col in color_map.items():
                    tex_obj.set_color_by_tex(token, col)
    return m.TransformMatchingTex(src_tex, dst_tex)


def FocusDimmer(
    active: m.Mobject | Iterable[m.Mobject],
    others: m.Mobject | Iterable[m.Mobject],
    opacity: float = 0.22,
) -> list[m.Animation]:
    """Return spotlighting animations that keep `active` bright and dim `others`."""
    active_list = [active] if isinstance(active, m.Mobject) else list(active)
    others_list = [others] if isinstance(others, m.Mobject) else list(others)

    anims: list[m.Animation] = []
    for mob in active_list:
        anims.append(mob.animate.set_opacity(1.0))
    for mob in others_list:
        anims.append(mob.animate.set_opacity(float(opacity)))
    return anims


def ClosingMotif(
    primary: str = "#4CC9F0",
    accent: str = "#FFD166",
    radius: float = 0.65,
) -> m.VGroup:
    """Clean geometric 1.5s closing signature emblem for Long videos."""
    outer = m.Circle(radius=radius, stroke_color=primary, stroke_width=3.2)
    inner = m.Circle(radius=radius * 0.56, stroke_color=accent, stroke_width=2.4)

    # Inscribed 6-point harmonic geometric star
    angles = np.linspace(0.0, 2.0 * np.pi, 7)[:-1]
    tri1_pts = [
        np.array([radius * 0.84 * np.cos(a), radius * 0.84 * np.sin(a), 0.0])
        for a in angles[0::2]
    ]
    tri2_pts = [
        np.array([radius * 0.84 * np.cos(a), radius * 0.84 * np.sin(a), 0.0])
        for a in angles[1::2]
    ]
    tri1 = m.Polygon(*tri1_pts, stroke_color=primary, stroke_width=1.8, stroke_opacity=0.85)
    tri2 = m.Polygon(*tri2_pts, stroke_color=accent, stroke_width=1.8, stroke_opacity=0.85)
    core = m.Dot(m.ORIGIN, radius=radius * 0.11, color=accent)

    emblem = m.VGroup(
        glow(outer, color=primary, layers=3, spread=9.0, opacity=0.18),
        tri1,
        tri2,
        glow(inner, color=accent, layers=2, spread=6.0, opacity=0.16),
        core,
    )
    return emblem


def make_badge(
    text: str | m.Mobject,
    *,
    text_color: str = "#F8FAFC",
    fill_color: str = "#09132B",
    stroke_color: str = "#4CC9F0",
    font_size: int = 26,
    pad_x: float = 0.34,
    pad_y: float = 0.18,
    corner_radius: float = 0.14,
    stroke_width: float = 2.0,
    fill_opacity: float = 0.92,
    max_width: float | None = None,
    bold: bool = False,
) -> m.VGroup:
    """Create a RoundedRectangle badge auto-sized cleanly around `text` with guaranteed padding."""
    if isinstance(text, m.Mobject):
        lbl = text
    else:
        lbl = m.Text(
            str(text),
            font_size=font_size,
            color=text_color,
            weight=m.BOLD if bold else m.NORMAL,
        )

    if max_width is not None:
        avail_w = max(0.2, float(max_width) - 2.0 * float(pad_x))
        if lbl.width > avail_w and lbl.width > 1e-6:
            lbl.scale(avail_w / float(lbl.width))

    box = m.RoundedRectangle(
        width=max(0.2, float(lbl.width) + 2.0 * float(pad_x)),
        height=max(0.2, float(lbl.height) + 2.0 * float(pad_y)),
        corner_radius=corner_radius,
        fill_color=fill_color,
        fill_opacity=fill_opacity,
        stroke_color=stroke_color,
        stroke_width=stroke_width,
    )
    lbl.move_to(box.get_center())
    badge = m.VGroup(box, lbl)
    setattr(badge, "_studio_role", "badge")
    return badge
