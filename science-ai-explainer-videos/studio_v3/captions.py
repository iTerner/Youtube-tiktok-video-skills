"""Automatic Shorts-only 1-line word-synced kinetic captions for Studio v3."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import TYPE_CHECKING, Any

import manimgx as m
import numpy as np

from studio_v3.config import StudioConfig

if TYPE_CHECKING:
    from studio_v3.scene import StudioScene

_SENTENCE_END_RE = re.compile(r"[.?!][\"')\]”’]*$")
_OUTER_PUNCT_RE = re.compile(r"^[^A-Za-z0-9]+|[^A-Za-z0-9]+$")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")

CAPTION_Z_INDEX = 50
CAPTION_MAX_WIDTH_PX = 820.0
CAPTION_RAIL_MARGIN_PX = 10.0


@dataclass(frozen=True)
class CaptionChunk:
    """A single 1-line caption phrase spanning a contiguous sequence of timed words."""

    words: list[dict[str, Any]]
    start: float
    end: float
    text: str


def _clean_word_token(raw: str) -> str:
    """Strip surrounding punctuation and lowercase a word for color-map matching."""
    stripped = _OUTER_PUNCT_RE.sub("", str(raw).strip()).lower()
    if stripped.endswith("'s") or stripped.endswith("\u2019s"):
        stripped = stripped[:-2]
    return _NON_ALNUM_RE.sub("", stripped)


def _stem_variants(token: str) -> set[str]:
    """Generate simple singular/plural stem variants for case-insensitive matching."""
    if not token:
        return set()
    variants = {token}
    if len(token) > 4 and token.endswith("ices"):
        variants.add(token[:-4] + "ix")
        variants.add(token[:-4] + "ex")
    if len(token) > 3 and token.endswith("ies"):
        variants.add(token[:-3] + "y")
    if len(token) > 3 and token.endswith("es"):
        variants.add(token[:-2])
        variants.add(token[:-1])
    if len(token) > 2 and token.endswith("s") and not token.endswith("ss"):
        variants.add(token[:-1])
    return variants


def group_words_to_lines(
    words: list[dict[str, Any]],
    max_words: int = 4,
    max_chars: int = 26,
    max_gap_s: float = 0.35,
) -> list[CaptionChunk]:
    """Group timed `words.json` items into sleek 1-line caption chunks.

    Breaks chunks on sentence-ending punctuation (`.?!`), silence gaps `> max_gap_s`,
    `max_words`, or `max_chars` (single words longer than `max_chars` are kept intact).
    """
    if not words:
        return []

    chunks: list[CaptionChunk] = []
    current: list[dict[str, Any]] = []
    current_texts: list[str] = []

    def _flush() -> None:
        nonlocal current, current_texts
        if not current:
            return
        text = " ".join(current_texts)
        chunks.append(
            CaptionChunk(
                words=list(current),
                start=float(current[0]["start"]),
                end=float(current[-1]["end"]),
                text=text,
            )
        )
        current = []
        current_texts = []

    for item in words:
        raw_word = str(item.get("word", "")).strip()
        if not raw_word:
            continue
        w_start = float(item["start"])
        w_end = float(item["end"])

        if current:
            prev_end = float(current[-1]["end"])
            gap = w_start - prev_end
            candidate_len = len(" ".join(current_texts)) + 1 + len(raw_word)
            if (
                gap > max_gap_s
                or len(current) >= max_words
                or candidate_len > max_chars
            ):
                _flush()

        # Preserve original dict fields while ensuring clean timing/text access
        entry = dict(item)
        entry["word"] = raw_word
        entry["start"] = w_start
        entry["end"] = w_end
        current.append(entry)
        current_texts.append(raw_word)

        if _SENTENCE_END_RE.search(raw_word):
            _flush()

    _flush()
    return chunks


def resolve_word_color(
    word: str,
    color_map: dict[str, str] | None,
    cfg: StudioConfig,
    is_active: bool,
) -> str:
    """Resolve the display hex color for a caption word using `color_map` + `cfg`.

    - Strips punctuation and matches case-insensitively (exact or singular/plural stem)
      against `color_map`, resolving tokens via `cfg.color(...)`.
    - Active spoken word: matched `color_map` color or `gold` (`#FFD166`).
    - Inactive word: matched `color_map` color or `white` (`#FFFFFF`).
    """
    cleaned = _clean_word_token(word)
    if cleaned and color_map:
        # 1. Exact normalized match
        for key, token in color_map.items():
            if _clean_word_token(key) == cleaned:
                return cfg.color(token)

        # 2. Singular/plural stem match
        word_stems = _stem_variants(cleaned)
        for key, token in color_map.items():
            key_clean = _clean_word_token(key)
            if key_clean and (word_stems & _stem_variants(key_clean)):
                return cfg.color(token)

    return cfg.color("gold") if is_active else cfg.color("white")


def _find_active_chunk_and_word(
    chunks: list[CaptionChunk],
    t: float,
) -> tuple[int, int] | None:
    """Locate `(chunk_idx, active_word_idx)` for scene time `t`, or `None` if silent."""
    for idx, chunk in enumerate(chunks):
        next_start = chunks[idx + 1].start if idx + 1 < len(chunks) else float("inf")
        display_end = min(chunk.end + 0.08, next_start - 1e-4)
        if chunk.start <= t <= display_end:
            active_idx = 0
            for w_idx, w in enumerate(chunk.words):
                w_start = float(w["start"])
                w_end = float(w["end"])
                if w_start <= t <= w_end:
                    return idx, w_idx
                if w_start <= t:
                    active_idx = w_idx
            return idx, active_idx
    return None


def _build_caption_line(
    chunk: CaptionChunk,
    active_idx: int,
    color_map: dict[str, str],
    cfg: StudioConfig,
    font_size: float,
    max_width: float,
) -> m.VGroup:
    """Build a single-line styled caption VGroup with obsidian backstroke."""
    obsidian = cfg.color("obsidian")
    word_mobs: list[m.Mobject] = []

    for idx, w in enumerate(chunk.words):
        is_active = idx == active_idx
        col = resolve_word_color(str(w["word"]), color_map, cfg, is_active=is_active)
        txt = m.Text(
            str(w["word"]),
            font_size=font_size * (1.08 if is_active else 1.0),
            weight="BOLD",
            color=col,
        )
        txt.set_stroke(color=obsidian, width=8.0, opacity=1.0, background=True)
        txt.set_z_index(CAPTION_Z_INDEX)
        word_mobs.append(txt)

    line = m.VGroup(*word_mobs)
    line.arrange(m.RIGHT, buff=font_size * 0.0042, aligned_edge=m.DOWN)
    if line.width > max_width and line.width > 1e-6:
        line.scale_to_fit_width(max_width)
    line.set_z_index(CAPTION_Z_INDEX)
    return line


def attach_shorts_captions(
    scene: StudioScene,
    words: list[dict[str, Any]],
    color_map: dict[str, str] | None = None,
) -> m.Mobject | None:
    """Attach an `always_redraw` 1-line kinetic caption overlay on Shorts scenes only.

    Returns `None` immediately when `scene.fmt != "short"` or captions are disabled in
    `scene.cfg.short.captions_enabled` (ensuring zero captions on Long videos).
    """
    if scene.fmt != "short" or not scene.cfg.short.captions_enabled:
        return None

    effective_color_map: dict[str, str] = (
        dict(color_map)
        if color_map is not None
        else dict(getattr(scene, "color_map", None) or {})
    )
    chunks = group_words_to_lines(words)

    cfg = scene.cfg
    base_anchor = scene.px_to_scene(cfg.short.width / 2.0, cfg.safe_zone.caption_y)

    # Stay strictly within both the 820 px cap and the right icon rail (x = 910)
    rail_safe_width_px = 2.0 * (
        float(cfg.safe_zone.right_rail_x) - float(cfg.short.width) / 2.0 - CAPTION_RAIL_MARGIN_PX
    )
    clamped_width_px = min(CAPTION_MAX_WIDTH_PX, rail_safe_width_px)
    max_width = scene.scene_units(clamped_width_px)

    # Scale font size proportionally to current Manim frame height
    base_font_size = float(m.config.frame_height) * 4.5

    cache: dict[tuple[int, int], m.VGroup] = {}

    def _render_caption() -> m.Mobject:
        t = float(scene.time)
        match = _find_active_chunk_and_word(chunks, t)
        if match is None:
            empty = m.VGroup()
            empty.set_z_index(CAPTION_Z_INDEX)
            return empty

        chunk_idx, active_idx = match
        key = (chunk_idx, active_idx)
        cached = cache.get(key)
        if cached is None:
            cached = _build_caption_line(
                chunks[chunk_idx],
                active_idx,
                effective_color_map,
                cfg,
                font_size=base_font_size,
                max_width=max_width,
            )
            cache[key] = cached

        mob = cached.copy()

        # Keep pinned inside the mobile safe zone even when MovingCameraScene zooms/pans
        frame = getattr(getattr(scene, "camera", None), "frame", None)
        fw = float(m.config.frame_width)
        fh = float(m.config.frame_height)
        if frame is not None and fw > 1e-6 and fh > 1e-6:
            scale_ratio = float(frame.height) / fh
            if abs(scale_ratio - 1.0) > 1e-5:
                mob.scale(scale_ratio)
            pos = frame.get_center() + np.array(
                [
                    (base_anchor[0] / fw) * float(frame.width),
                    (base_anchor[1] / fh) * float(frame.height),
                    0.0,
                ],
                dtype=float,
            )
            mob.move_to(pos)
        else:
            mob.move_to(base_anchor)

        mob.set_z_index(CAPTION_Z_INDEX)
        return mob

    overlay = _render_caption()
    overlay.set_z_index(CAPTION_Z_INDEX)

    def _update_overlay(mob: m.Mobject) -> None:
        fresh = _render_caption()
        if mob.submobjects:
            mob.remove(*list(mob.submobjects))
        if fresh.submobjects:
            mob.add(*list(fresh.submobjects))
        mob.set_z_index(CAPTION_Z_INDEX)

    overlay.add_updater(_update_overlay)
    scene.add(overlay)
    return overlay
