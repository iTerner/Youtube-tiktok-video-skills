"""Tests for studio_v3.captions."""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path

import manimgx as m
import numpy as np

from studio_v3.captions import (
    CAPTION_Z_INDEX,
    CaptionChunk,
    attach_shorts_captions,
    group_words_to_lines,
    resolve_word_color,
)
from studio_v3.config import load_config
from studio_v3.scene import StudioScene


def test_group_words_respects_length_and_punctuation():
    words = [
        {"word": "Write", "start": 0.0, "end": 0.2},
        {"word": "the", "start": 0.2, "end": 0.3},
        {"word": "primes.", "start": 0.3, "end": 0.6},
        {"word": "Diagonal", "start": 0.8, "end": 1.1},
        {"word": "lines", "start": 1.1, "end": 1.4},
        {"word": "appear", "start": 1.4, "end": 1.7},
        {"word": "immediately!", "start": 1.7, "end": 2.1},
    ]
    chunks = group_words_to_lines(words, max_words=4, max_chars=26)
    assert len(chunks) >= 2
    assert isinstance(chunks[0], CaptionChunk)
    assert chunks[0].text == "Write the primes."
    assert chunks[0].start == 0.0
    assert chunks[0].end == 0.6
    for c in chunks:
        assert len(c.words) <= 4
        assert len(c.text) <= 26 or len(c.words) == 1


def test_group_words_breaks_on_gap_max_words_max_chars_and_single_long_word():
    assert group_words_to_lines([]) == []

    words = [
        {"word": "One", "start": 0.0, "end": 0.2},
        {"word": "two", "start": 0.22, "end": 0.4},
        # Silence gap > 0.35s forces break
        {"word": "three", "start": 0.90, "end": 1.1},
        {"word": "four", "start": 1.12, "end": 1.3},
        {"word": "five", "start": 1.32, "end": 1.5},
        {"word": "six", "start": 1.52, "end": 1.7},
        # 5th word exceeds max_words=4
        {"word": "seven", "start": 1.72, "end": 1.9},
        # Single word longer than max_chars stays intact in its own chunk
        {"word": "supercalifragilisticexpialidocious", "start": 1.95, "end": 2.4},
        {"word": "   ", "start": 2.4, "end": 2.45},
    ]
    chunks = group_words_to_lines(words, max_words=4, max_chars=26, max_gap_s=0.35)
    assert [c.text for c in chunks] == [
        "One two",
        "three four five six",
        "seven",
        "supercalifragilisticexpialidocious",
    ]


def test_resolve_word_color_handles_color_map_stems_and_defaults():
    cfg = load_config()
    color_map = {
        "prime": "cyan",
        "neurons": "mint",
        "matrix": "coral",
        "entry": "violet",
        "custom": "#123456",
    }

    # Exact + punctuation stripped + case-insensitive
    assert resolve_word_color("Prime!", color_map, cfg, is_active=True) == cfg.color("cyan")
    assert resolve_word_color("PRIME,", color_map, cfg, is_active=False) == cfg.color("cyan")
    assert resolve_word_color("Custom.", color_map, cfg, is_active=False) == "#123456"

    # Singular/plural stem + possessive matching
    assert resolve_word_color("primes?", color_map, cfg, is_active=True) == cfg.color("cyan")
    assert resolve_word_color("prime's", color_map, cfg, is_active=False) == cfg.color("cyan")
    assert resolve_word_color("neuron", color_map, cfg, is_active=False) == cfg.color("mint")
    assert resolve_word_color("matrices", color_map, cfg, is_active=True) == cfg.color("coral")
    assert resolve_word_color("entries.", color_map, cfg, is_active=False) == cfg.color("violet")

    # Unmatched defaults: gold when active, white when inactive
    assert resolve_word_color("appear", color_map, cfg, is_active=True) == cfg.color("gold")
    assert resolve_word_color("appear", color_map, cfg, is_active=False) == cfg.color("white")
    assert resolve_word_color("appear", {}, cfg, is_active=True) == "#FFD166"
    assert resolve_word_color("appear", {}, cfg, is_active=False) == "#FFFFFF"


def test_attach_shorts_captions_noop_on_long_or_disabled():
    cfg = load_config()
    m.config.pixel_width, m.config.pixel_height, m.config.frame_rate = 320, 180, 10
    words = [{"word": "Hello", "start": 0.0, "end": 0.5}]

    long_scene = StudioScene(cfg=cfg, fmt="long", color_map={"hello": "cyan"})
    before_count = len(long_scene.mobjects)
    assert attach_shorts_captions(long_scene, words, color_map={"hello": "cyan"}) is None
    assert len(long_scene.mobjects) == before_count

    disabled_cfg = replace(cfg, short=replace(cfg.short, captions_enabled=False))
    short_disabled = StudioScene(cfg=disabled_cfg, fmt="short")
    assert attach_shorts_captions(short_disabled, words, color_map={}) is None


def test_attach_shorts_captions_renders_inside_safe_zone(tmp_path: Path):
    cfg = load_config()
    beats = [
        {"id": "b1", "start": 0.0, "end": 1.6, "role": "hook", "climax": False, "pause_after_s": 0.0},
    ]
    words = [
        {"word": "Hundred", "start": 0.10, "end": 0.35, "beat_id": "b1"},
        {"word": "neurons", "start": 0.36, "end": 0.65, "beat_id": "b1"},
        {"word": "hold", "start": 0.66, "end": 0.85, "beat_id": "b1"},
        {"word": "superposition!", "start": 0.86, "end": 1.10, "beat_id": "b1"},
    ]
    (tmp_path / "beats.json").write_text(json.dumps(beats), encoding="utf-8")
    (tmp_path / "words.json").write_text(json.dumps(words), encoding="utf-8")

    observed: dict[str, object] = {}

    class ShortCaptionScene(StudioScene):
        def choreograph(self) -> None:
            overlay = attach_shorts_captions(
                self,
                self._words,
                color_map={"neuron": "cyan", "superposition": "mint"},
            )
            observed["overlay"] = overlay
            with self.beat("b1") as b:
                dot = m.Dot(color=self.color("gold"))
                b.play(m.FadeIn(dot), run_time=0.45)
                # Mid-chunk active speech snapshot (around t = 0.45s -> "Hundred neurons hold")
                assert overlay is not None
                observed["active_len"] = len(overlay)
                observed["active_center"] = overlay.get_center().copy()
                observed["active_width"] = float(overlay.width)
                observed["active_right"] = float(overlay.get_right()[0])
                observed["active_z"] = overlay.z_index
                # Advance to second chunk ("superposition!") at t = 1.0s
                b.hold(until=1.0)
                observed["chunk2_len"] = len(overlay)
                # Advance past the chunk end + 0.08s hold grace into silence
                b.hold(until=1.45)
                observed["silent_len"] = len(overlay)

    m.config.pixel_width, m.config.pixel_height, m.config.frame_rate = 180, 320, 10

    sc = ShortCaptionScene(
        cfg=cfg,
        fmt="short",
        beats_path=tmp_path / "beats.json",
        words_path=tmp_path / "words.json",
        out_dir=tmp_path,
        color_map={"neuron": "cyan"},
    )
    frames: list[int] = []
    sc.render(frames=lambda f: frames.append(f.index))

    assert len(frames) >= 6
    assert frames[-1] >= 10
    assert np.isclose(float(sc.time), 1.6, atol=0.15)
    assert isinstance(observed["overlay"], m.Mobject)
    assert observed["active_z"] == CAPTION_Z_INDEX
    assert int(observed["active_len"]) == 3  # "Hundred neurons hold" (20 chars <= 26)
    assert int(observed["chunk2_len"]) == 1  # "superposition!" split onto second chunk
    assert int(observed["silent_len"]) == 0  # cleared cleanly during silence

    expected_anchor = sc.px_to_scene(cfg.short.width / 2.0, cfg.safe_zone.caption_y)
    center = np.asarray(observed["active_center"])
    assert np.isclose(center[0], expected_anchor[0], atol=0.05)
    assert np.isclose(center[1], expected_anchor[1], atol=0.05)

    # Strictly within 820 px width cap and clear of right icon rail (x = 910 px)
    assert float(observed["active_width"]) <= sc.scene_units(820.0) + 1e-4
    right_rail_scene_x = float(sc.px_to_scene(cfg.safe_zone.right_rail_x, cfg.safe_zone.caption_y)[0])
    assert float(observed["active_right"]) < right_rail_scene_x
