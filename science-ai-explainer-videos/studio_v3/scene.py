"""Audio-synced Manim scene runtime for 3Blue1Brown Pair Studio v3."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import manimgx as m
import numpy as np

from studio_v3.config import StudioConfig, load_config
from studio_v3.contrast import BACKDROP_PEAK_HEX, contrast_ratio, hex_to_rgb, rgb_to_hex

_TOKEN_RE = re.compile(r"[^a-z0-9']+")

_TEXT_MOBJECT_TYPES: tuple[type, ...] = tuple(
    cls
    for cls in (
        getattr(m, "Text", None),
        getattr(m, "Tex", None),
        getattr(m, "MathTex", None),
        getattr(m, "Paragraph", None),
        getattr(m, "MarkupText", None),
    )
    if isinstance(cls, type)
)

_RECT_MOBJECT_TYPES: tuple[type, ...] = tuple(
    cls
    for cls in (
        getattr(m, "RoundedRectangle", None),
        getattr(m, "Rectangle", None),
    )
    if isinstance(cls, type)
)


def _norm_token(text: str) -> str:
    return _TOKEN_RE.sub("", text.lower())


def _is_mobject_visible(mob: m.Mobject) -> bool:
    """Return False if all family members with opacity getters have opacity < 0.05."""
    try:
        family = mob.get_family()
    except Exception:
        family = [mob]

    found_opacity = False
    max_opacity = 0.0
    for sub in family:
        for attr in ("get_fill_opacity", "get_stroke_opacity"):
            getter = getattr(sub, attr, None)
            if callable(getter):
                try:
                    val = float(getter())
                except Exception:
                    continue
                found_opacity = True
                if val > max_opacity:
                    max_opacity = val
                    if max_opacity >= 0.05:
                        return True
    if found_opacity and max_opacity < 0.05:
        return False
    return True


def _classify_mobject(mob: m.Mobject) -> tuple[str, str]:
    """Return `(kind, label)` for a top-level mobject, respecting explicit `tag_role`."""
    tagged_role = getattr(mob, "_studio_role", None)
    tagged_label = str(getattr(mob, "_studio_label", "") or "")

    try:
        family = mob.get_family()
    except Exception:
        family = [mob]

    if tagged_role is not None:
        kind = str(tagged_role)
    else:
        has_text = bool(_TEXT_MOBJECT_TYPES) and any(
            isinstance(sub, _TEXT_MOBJECT_TYPES) for sub in family
        )
        has_rect = bool(_RECT_MOBJECT_TYPES) and any(
            isinstance(sub, _RECT_MOBJECT_TYPES) for sub in family
        )
        if has_text and has_rect:
            kind = "badge"
        elif has_text:
            kind = "text"
        else:
            kind = "diagram"

    if tagged_label:
        label = tagged_label
    else:
        extracted = ""
        for sub in family:
            for text_attr in ("text", "tex_string", "original_text"):
                val = getattr(sub, text_attr, None)
                if isinstance(val, str) and val.strip():
                    extracted = " ".join(val.strip().split())[:36]
                    break
            if extracted:
                break
        label = extracted or type(mob).__name__

    return kind, label


def _to_hex_color(color_val: Any) -> str | None:
    """Safely convert a manimgx ManimColor, hex string, or RGB sequence to `#RRGGBB`."""
    if color_val is None:
        return None
    if hasattr(color_val, "to_hex") and callable(color_val.to_hex):
        try:
            return rgb_to_hex(hex_to_rgb(str(color_val.to_hex())))
        except Exception:
            pass
    if isinstance(color_val, str):
        s = color_val.strip()
        if not s:
            return None
        try:
            return rgb_to_hex(hex_to_rgb(s))
        except Exception:
            return None
    if isinstance(color_val, (list, tuple, np.ndarray)):
        if len(color_val) == 0:
            return None
        if not isinstance(color_val[0], (int, float, np.integer, np.floating)):
            return _to_hex_color(color_val[0])
        if len(color_val) >= 3:
            try:
                rgb = [float(color_val[0]), float(color_val[1]), float(color_val[2])]
                if max(rgb) <= 1.0:
                    rgb = [c * 255.0 for c in rgb]
                return rgb_to_hex((int(round(rgb[0])), int(round(rgb[1])), int(round(rgb[2]))))
            except Exception:
                return None
    return None


def _extract_mobject_contrast(mob: m.Mobject, kind: str) -> tuple[str, float, float]:
    """Return `(color_hex, opacity, contrast_ratio)` for the highest-contrast visible submobject."""
    try:
        members = list(mob.family_members_with_points())
    except Exception:
        members = []
    if not members:
        try:
            members = list(mob.get_family())
        except Exception:
            members = [mob]

    candidates: list[tuple[str, float]] = []
    for sub in members:
        is_badge_rect = (
            kind == "badge"
            and bool(_RECT_MOBJECT_TYPES)
            and isinstance(sub, _RECT_MOBJECT_TYPES)
        )

        # Fill paint (skip dark background rectangles on badges so we measure text/border)
        if not is_badge_rect:
            fill_op_getter = getattr(sub, "get_fill_opacity", None)
            if callable(fill_op_getter):
                try:
                    fill_op = float(fill_op_getter())
                except Exception:
                    fill_op = 0.0
                if fill_op >= 0.05:
                    fill_col = None
                    for attr in ("get_fill_color", "get_color"):
                        getter = getattr(sub, attr, None)
                        if callable(getter):
                            try:
                                fill_col = _to_hex_color(getter())
                            except Exception:
                                fill_col = None
                            if fill_col is not None:
                                break
                    if fill_col is not None:
                        candidates.append((fill_col, max(0.0, min(1.0, fill_op))))

        # Stroke paint (only when stroke_width > 0)
        stroke_op_getter = getattr(sub, "get_stroke_opacity", None)
        if callable(stroke_op_getter):
            try:
                stroke_op = float(stroke_op_getter())
            except Exception:
                stroke_op = 0.0
            stroke_w_getter = getattr(sub, "get_stroke_width", None)
            try:
                stroke_w = float(stroke_w_getter()) if callable(stroke_w_getter) else 1.0
            except Exception:
                stroke_w = 1.0
            if stroke_op >= 0.05 and stroke_w > 0.0:
                stroke_col = None
                for attr in ("get_stroke_color", "get_color"):
                    getter = getattr(sub, attr, None)
                    if callable(getter):
                        try:
                            stroke_col = _to_hex_color(getter())
                        except Exception:
                            stroke_col = None
                        if stroke_col is not None:
                            break
                if stroke_col is not None:
                    candidates.append((stroke_col, max(0.0, min(1.0, stroke_op))))

    if not candidates:
        fallback_col = None
        getter = getattr(mob, "get_color", None)
        if callable(getter):
            try:
                fallback_col = _to_hex_color(getter())
            except Exception:
                fallback_col = None
        best_hex = fallback_col or "#FFFFFF"
        best_op = 1.0
        best_ratio = contrast_ratio(best_hex, BACKDROP_PEAK_HEX, opacity=best_op)
        return best_hex, round(best_op, 3), round(best_ratio, 2)

    best_hex = candidates[0][0]
    best_op = candidates[0][1]
    best_ratio = -1.0
    for cand_hex, cand_op in candidates:
        ratio = contrast_ratio(cand_hex, BACKDROP_PEAK_HEX, opacity=cand_op)
        if ratio > best_ratio:
            best_ratio = ratio
            best_hex = cand_hex
            best_op = cand_op

    return best_hex, round(best_op, 3), round(best_ratio, 2)


def build_radial_obsidian_backdrop(
    cfg: StudioConfig,
    fmt: str,
    grid_opacity: float = 0.08,
) -> m.VGroup:
    """Build the signature radial-obsidian vignette (#040712 -> #000000) + faint depth grid."""
    # Validate format via cfg
    cfg.format_spec(fmt)

    fw = float(m.config.frame_width)
    fh = float(m.config.frame_height)
    pad = 1.45

    backdrop = m.VGroup()

    base = m.Rectangle(
        width=fw * pad,
        height=fh * pad,
        fill_color=cfg.color("black"),
        fill_opacity=1.0,
        stroke_width=0,
    )
    backdrop.add(base)

    # Layered radial obsidian vignette (#040712 core fading smoothly into #000000 edges)
    obsidian_hex = cfg.color("obsidian")
    vignette_radii = [
        (0.95, 0.28, obsidian_hex),
        (0.76, 0.36, obsidian_hex),
        (0.58, 0.44, "#060C1E"),
        (0.40, 0.34, "#08122B"),
        (0.24, 0.20, "#0B1938"),
    ]
    for frac, alpha, col in vignette_radii:
        glow_oval = m.Ellipse(
            width=fw * frac * 1.15,
            height=fh * frac * 1.15,
            fill_color=col,
            fill_opacity=alpha,
            stroke_width=0,
        )
        backdrop.add(glow_oval)

    # Ultra-faint coordinate depth grid
    if grid_opacity > 0.0:
        grid = m.VGroup()
        half_w = fw * 0.65
        half_h = fh * 0.65
        step = 1.0
        grid_color = cfg.color("cyan")

        x_vals = np.arange(-np.floor(half_w), np.floor(half_w) + 0.5, step)
        for x in x_vals:
            is_axis = abs(float(x)) < 1e-6
            line = m.Line(
                np.array([float(x), -half_h, 0.0]),
                np.array([float(x), half_h, 0.0]),
                stroke_color=grid_color,
                stroke_width=1.0 if is_axis else 0.65,
                stroke_opacity=min(1.0, grid_opacity * (1.6 if is_axis else 1.0)),
            )
            grid.add(line)

        y_vals = np.arange(-np.floor(half_h), np.floor(half_h) + 0.5, step)
        for y in y_vals:
            is_axis = abs(float(y)) < 1e-6
            line = m.Line(
                np.array([-half_w, float(y), 0.0]),
                np.array([half_w, float(y), 0.0]),
                stroke_color=grid_color,
                stroke_width=1.0 if is_axis else 0.65,
                stroke_opacity=min(1.0, grid_opacity * (1.6 if is_axis else 1.0)),
            )
            grid.add(line)

        backdrop.add(grid)

    backdrop.set_z_index(-100)
    return backdrop


class BeatContext:
    """Frame-locked beat timing context manager returned by `StudioScene.beat(...)`."""

    def __init__(
        self,
        scene: StudioScene,
        beat: dict[str, Any],
        words: list[dict[str, Any]],
    ) -> None:
        self._scene = scene
        self._beat = beat
        self._words = words
        self.beat_id: str = str(beat["id"])
        self.start: float = float(beat["start"])
        self.end: float = float(beat["end"])
        self.role: str = str(beat.get("role", "dig"))
        self.climax: bool = bool(beat.get("climax", False))

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)

    @property
    def remaining(self) -> float:
        return max(0.0, self.end - float(self._scene.time))

    def __enter__(self) -> BeatContext:
        gap = self.start - float(self._scene.time)
        if gap > 1e-4:
            self._scene.wait(gap)
        if not self._scene._geometry_log:
            self._scene._snapshot_geometry(f"{self.beat_id}:start")
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if exc_type is None:
            self.hold(self.end)
            self._scene._snapshot_geometry(self.beat_id)

    def _find_phrase_time(self, phrase: str) -> float | None:
        tokens = [_norm_token(tok) for tok in phrase.split() if _norm_token(tok)]
        if not tokens or not self._words:
            return None

        word_norms = [_norm_token(str(w.get("word", ""))) for w in self._words]
        n_tok = len(tokens)

        # Exact contiguous word sequence match
        for i in range(len(word_norms) - n_tok + 1):
            if word_norms[i : i + n_tok] == tokens:
                return float(self._words[i]["start"])

        # Fallback: single-token prefix/substring match
        if n_tok == 1:
            needle = tokens[0]
            for i, wn in enumerate(word_norms):
                if needle and needle in wn:
                    return float(self._words[i]["start"])

        return None

    def at(self, phrase: str, offset_s: float = 0.04, *, strict: bool = False) -> float:
        """Wait cleanly to the matched phrase's start timestamp (+ offset_s) within this beat."""
        matched = self._find_phrase_time(phrase)
        if matched is None:
            if strict:
                raise ValueError(
                    f"Phrase {phrase!r} not found in beat {self.beat_id!r} words"
                )
            return float(self._scene.time)

        target = min(self.end, max(self.start, matched + float(offset_s)))
        dt = target - float(self._scene.time)
        if dt > 1e-4:
            self._scene.wait(dt)
        return float(self._scene.time)

    def sfx(self, kind: str, intensity: float = 1.0) -> None:
        """Log an animation-synced SFX cue at the current scene timestamp."""
        self._scene._sfx_cues.append(
            {
                "time_s": round(float(self._scene.time), 4),
                "kind": str(kind),
                "intensity": float(intensity),
            }
        )

    def play(
        self,
        *anims: m.Animation,
        run_time: float | None = None,
        sfx: str | None = None,
        sfx_intensity: float = 1.0,
        **kwargs: Any,
    ) -> None:
        """Play animations clamped cleanly within `b.end`, logging SFX and motion intervals."""
        rem = self.remaining
        if sfx is not None:
            self.sfx(sfx, intensity=sfx_intensity)

        if rem <= 1e-4 or not anims:
            return

        rt = float(run_time) if run_time is not None else min(1.0, rem)
        rt = min(rt, rem)
        if rt <= 1e-4:
            return

        play_kwargs = dict(kwargs)
        if rt > 2.0:
            has_fade_in = any(isinstance(a, m.FadeIn) for a in anims)
            shared_rf = play_kwargs.pop("rate_func", None) if has_fade_in else None
            for anim in anims:
                if isinstance(anim, m.FadeIn):
                    explicit_rt = None
                    call_info = getattr(anim, "_call", None)
                    if (
                        isinstance(call_info, tuple)
                        and len(call_info) == 2
                        and isinstance(call_info[1], dict)
                    ):
                        explicit_rt = call_info[1].get("run_time")
                    if explicit_rt is not None and float(explicit_rt) <= 2.0:
                        target_ramp_s = max(0.05, float(explicit_rt))
                    else:
                        target_ramp_s = 0.85
                    ramp_frac = min(1.0, target_ramp_s / rt)
                    orig_rf = getattr(anim, "rate_func", m.smooth)
                    anim.rate_func = (
                        lambda alpha, _rf=orig_rf, _f=ramp_frac: _rf(min(1.0, alpha / _f))
                    )
                elif shared_rf is not None:
                    setattr(anim, "rate_func", shared_rf)

        t0 = float(self._scene.time)
        self._scene.play(*anims, run_time=rt, **play_kwargs)
        t1 = float(self._scene.time)
        self._scene._motion_log.append(
            {
                "start": round(t0, 4),
                "end": round(t1, 4),
                "beat_id": self.beat_id,
            }
        )
        self._scene._snapshot_geometry(self.beat_id)

    def hold(self, until: float | None = None) -> None:
        """Hold cleanly to `until` (or `self.end`), never overrunning the beat boundary."""
        target = self.end if until is None else min(float(until), self.end)
        dt = target - float(self._scene.time)
        if dt > 1e-4:
            self._scene.wait(dt)


class StudioScene(m.MovingCameraScene):
    """Base audio-locked MovingCameraScene for 3Blue1Brown Pair Studio v3."""

    def __init__(
        self,
        *,
        cfg: StudioConfig | None = None,
        fmt: str = "long",
        beats_path: Path | None = None,
        words_path: Path | None = None,
        out_dir: Path | None = None,
        color_map: dict[str, str] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.cfg: StudioConfig = cfg if cfg is not None else load_config()
        self.fmt: str = fmt
        self.format_spec = self.cfg.format_spec(fmt)
        self.beats_path: Path | None = Path(beats_path) if beats_path is not None else None
        self.words_path: Path | None = Path(words_path) if words_path is not None else None
        self.out_dir: Path | None = Path(out_dir) if out_dir is not None else None
        self.color_map: dict[str, str] = dict(color_map or {})

        self._beats_list: list[dict[str, Any]] = []
        self._beats: dict[str, dict[str, Any]] = {}
        self._words: list[dict[str, Any]] = []
        self._words_by_beat: dict[str, list[dict[str, Any]]] = {}
        self._sfx_cues: list[dict[str, Any]] = []
        self._motion_log: list[dict[str, Any]] = []
        self._geometry_log: list[dict[str, Any]] = []
        self.backdrop: m.VGroup | None = None

        if self.beats_path is not None and self.beats_path.exists():
            raw_beats = json.loads(self.beats_path.read_text(encoding="utf-8"))
            self._beats_list = list(raw_beats)
            self._beats = {str(b["id"]): b for b in self._beats_list}

        if self.words_path is not None and self.words_path.exists():
            raw_words = json.loads(self.words_path.read_text(encoding="utf-8"))
            self._words = list(raw_words)
            for w in self._words:
                bid = w.get("beat_id")
                if bid is not None:
                    self._words_by_beat.setdefault(str(bid), []).append(w)

    def color(self, token_or_concept: str) -> str:
        """Resolve a concept name from `color_map` or a palette token/hex via `cfg.color(...)`."""
        if token_or_concept in self.color_map:
            return self.cfg.color(self.color_map[token_or_concept])
        return self.cfg.color(token_or_concept)

    def px_to_scene(self, x: float, y: float) -> np.ndarray:
        """Convert top-left pixel coordinates `(x, y)` into Manim scene coordinates."""
        fw = float(m.config.frame_width)
        fh = float(m.config.frame_height)
        w = float(self.format_spec.width)
        h = float(self.format_spec.height)
        sx = (float(x) / w - 0.5) * fw
        sy = (0.5 - float(y) / h) * fh
        return np.array([sx, sy, 0.0], dtype=float)

    def scene_units(self, px: float) -> float:
        """Convert a pixel length into Manim scene units."""
        fh = float(m.config.frame_height)
        h = float(self.format_spec.height)
        return float(px) * (fh / h)

    def _camera_frame_bounds(self) -> tuple[float, float, float, float]:
        """Return `(cx, cy, fw, fh)` for the active camera frame."""
        frame = getattr(self.camera, "frame", None)
        if frame is not None:
            try:
                center = frame.get_center()
                fw = float(frame.width)
                fh = float(frame.height)
                if fw > 1e-6 and fh > 1e-6:
                    return float(center[0]), float(center[1]), fw, fh
            except Exception:
                pass
        return 0.0, 0.0, float(m.config.frame_width), float(m.config.frame_height)

    def scene_box_px(self, mob: m.Mobject) -> tuple[float, float, float, float]:
        """Map `mob`'s bounding box into camera-aware screen pixel coordinates `(x0, y0, x1, y1)`."""
        cx, cy, fw, fh = self._camera_frame_bounds()
        w = float(self.format_spec.width)
        h = float(self.format_spec.height)

        left = float(mob.get_left()[0])
        right = float(mob.get_right()[0])
        top = float(mob.get_top()[1])
        bottom = float(mob.get_bottom()[1])

        x0 = ((left - cx) / fw + 0.5) * w
        x1 = ((right - cx) / fw + 0.5) * w
        y0 = (0.5 - (top - cy) / fh) * h
        y1 = (0.5 - (bottom - cy) / fh) * h
        return (x0, y0, x1, y1)

    def clamp_to_frame(self, mob: m.Mobject, margin_px: float = 48.0) -> m.Mobject:
        """Shift `mob` inward so its screen bounding box stays at least `margin_px` inside all edges."""
        x0, y0, x1, y1 = self.scene_box_px(mob)
        _, _, fw, fh = self._camera_frame_bounds()
        w = float(self.format_spec.width)
        h = float(self.format_spec.height)
        margin = float(margin_px)

        box_w = x1 - x0
        box_h = y1 - y0

        if box_w > max(0.0, w - 2.0 * margin):
            dx_px = (w * 0.5) - (x0 + x1) * 0.5
        elif x0 < margin:
            dx_px = margin - x0
        elif x1 > w - margin:
            dx_px = (w - margin) - x1
        else:
            dx_px = 0.0

        if box_h > max(0.0, h - 2.0 * margin):
            dy_px = (h * 0.5) - (y0 + y1) * 0.5
        elif y0 < margin:
            dy_px = margin - y0
        elif y1 > h - margin:
            dy_px = (h - margin) - y1
        else:
            dy_px = 0.0

        if abs(dx_px) > 1e-6 or abs(dy_px) > 1e-6:
            dx_scene = (dx_px / w) * fw
            dy_scene = -(dy_px / h) * fh
            mob.shift(np.array([dx_scene, dy_scene, 0.0], dtype=float))
        return mob

    def tag_role(self, mob: m.Mobject, kind: str, label: str = "") -> m.Mobject:
        """Attach `_studio_role` (`text|badge|diagram|decor`) and `_studio_label` metadata to `mob`."""
        setattr(mob, "_studio_role", str(kind))
        setattr(mob, "_studio_label", str(label))
        return mob

    def show_chapter_card(
        self,
        act_label: str,
        title: str,
        beat: BeatContext,
        *,
        duration: float = 1.6,
        accent: str = "cyan",
    ) -> None:
        """Render a brief centered 3Blue1Brown-style chapter card that fades out and removes cleanly."""
        total = min(float(duration), beat.remaining)
        if total <= 1e-3:
            return

        cx, cy, fw, _ = self._camera_frame_bounds()
        accent_color = self.color(accent)
        text_color = self.color("text")

        eyebrow = m.Text(str(act_label).upper(), font_size=26, color=accent_color)
        heading = m.Text(str(title), font_size=46, color=text_color, weight=m.BOLD)
        rule_w = min(fw * 0.42, max(2.2, heading.width * 0.72))
        rule = m.Line(
            np.array([-rule_w * 0.5, 0.0, 0.0]),
            np.array([rule_w * 0.5, 0.0, 0.0]),
            stroke_color=accent_color,
            stroke_width=2.5,
            stroke_opacity=0.85,
        )

        card = m.VGroup(eyebrow, heading, rule).arrange(m.DOWN, buff=0.28)
        if card.width > fw * 0.84:
            card.scale((fw * 0.84) / card.width)
        card.move_to(np.array([cx, cy, 0.0], dtype=float))
        self.clamp_to_frame(card, margin_px=48.0)
        self.tag_role(card, "badge", f"chapter_card:{act_label}")

        fade_in = min(0.35, total * 0.25)
        fade_out = min(0.35, total * 0.25)
        hold_s = max(0.0, total - fade_in - fade_out)

        beat.play(m.FadeIn(card, shift=m.UP * 0.15), run_time=fade_in)
        if hold_s > 1e-4:
            beat.hold(float(self.time) + hold_s)
        beat.play(m.FadeOut(card, shift=m.UP * 0.1), run_time=fade_out)
        self.remove(card)

    def _snapshot_geometry(self, beat_id: str) -> None:
        """Record screen-space bounding boxes for all visible top-level foreground mobjects."""
        cam_frame = getattr(self.camera, "frame", None)
        objects: list[dict[str, Any]] = []

        for mob in list(self.mobjects):
            if mob is self.backdrop or mob is cam_frame:
                continue
            if getattr(mob, "_studio_role", None) == "decor":
                continue
            if not _is_mobject_visible(mob):
                continue

            try:
                x0, y0, x1, y1 = self.scene_box_px(mob)
            except Exception:
                continue

            if not all(np.isfinite([x0, y0, x1, y1])):
                continue
            if (x1 - x0) <= 1e-3 or (y1 - y0) <= 1e-3:
                continue

            kind, label = _classify_mobject(mob)
            if kind == "decor":
                continue

            color_hex, eff_opacity, ratio = _extract_mobject_contrast(mob, kind)

            entry: dict[str, Any] = {
                "label": label,
                "kind": kind,
                "box_px": [
                    round(float(x0), 1),
                    round(float(y0), 1),
                    round(float(x1), 1),
                    round(float(y1), 1),
                ],
                "color_hex": color_hex,
                "opacity": eff_opacity,
                "contrast_ratio": ratio,
            }

            if kind == "badge":
                try:
                    family = mob.get_family()
                except Exception:
                    family = [mob]
                rect_boxes: list[tuple[float, float, float, float]] = []
                text_boxes: list[tuple[float, float, float, float]] = []
                for sub in family:
                    if _RECT_MOBJECT_TYPES and isinstance(sub, _RECT_MOBJECT_TYPES):
                        try:
                            rb = self.scene_box_px(sub)
                            if all(np.isfinite(rb)) and (rb[2] - rb[0]) > 1e-3 and (rb[3] - rb[1]) > 1e-3:
                                rect_boxes.append(rb)
                        except Exception:
                            pass
                    elif _TEXT_MOBJECT_TYPES and isinstance(sub, _TEXT_MOBJECT_TYPES):
                        try:
                            tb = self.scene_box_px(sub)
                            if all(np.isfinite(tb)) and (tb[2] - tb[0]) > 1e-3 and (tb[3] - tb[1]) > 1e-3:
                                text_boxes.append(tb)
                        except Exception:
                            pass
                if rect_boxes and text_boxes:
                    rx0, ry0, rx1, ry1 = max(rect_boxes, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
                    tx0 = min(b[0] for b in text_boxes)
                    ty0 = min(b[1] for b in text_boxes)
                    tx1 = max(b[2] for b in text_boxes)
                    ty1 = max(b[3] for b in text_boxes)
                    min_pad = min(tx0 - rx0, ty0 - ry0, rx1 - tx1, ry1 - ty1)
                    entry["text_overflows_box"] = bool(min_pad < 3.0)
                    entry["box_padding_px"] = round(float(min_pad), 1)

            objects.append(entry)

        self._geometry_log.append(
            {
                "t": round(float(self.time), 4),
                "beat_id": str(beat_id),
                "objects": objects,
            }
        )

    def beat(self, beat_id: str) -> BeatContext:
        """Return a frame-locked `BeatContext` for `beat_id`."""
        if beat_id not in self._beats:
            raise KeyError(f"Unknown beat_id {beat_id!r}; available: {list(self._beats)}")
        b = self._beats[beat_id]
        words = self._words_by_beat.get(beat_id)
        if words is None:
            b_start = float(b["start"])
            b_end = float(b["end"])
            words = [
                w
                for w in self._words
                if (b_start - 0.05) <= float(w.get("start", -1.0)) <= (b_end + 0.05)
            ]
        return BeatContext(self, b, words)

    def choreograph(self) -> None:
        """Override in subclasses to choreograph beats and coupled visuals."""

    def construct(self) -> None:
        self.backdrop = build_radial_obsidian_backdrop(self.cfg, self.fmt)
        self.add(self.backdrop)
        self.choreograph()

        if self.out_dir is not None:
            self.out_dir.mkdir(parents=True, exist_ok=True)
            (self.out_dir / "sfx_cues.json").write_text(
                json.dumps(self._sfx_cues, indent=2),
                encoding="utf-8",
            )
            (self.out_dir / "motion_log.json").write_text(
                json.dumps(self._motion_log, indent=2),
                encoding="utf-8",
            )
            (self.out_dir / "geometry_log.json").write_text(
                json.dumps(self._geometry_log, indent=2),
                encoding="utf-8",
            )
