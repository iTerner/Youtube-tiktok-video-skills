"""Unit and end-to-end tests for studio_v3.render and studio_v3.qa."""

from __future__ import annotations

import json
import math
from pathlib import Path
import wave

import numpy as np
from PIL import Image

from studio_v3.config import load_config
from studio_v3.qa import (
    build_contact_sheets,
    check_geometry_layout,
    check_static_holds,
    probe_media,
    run_qa,
)
from studio_v3.render import load_hero_thumb_fn, load_scene_class, render_video


def _write_synthetic_voice_wav(path: Path, duration_s: float = 1.2, sr: int = 48000) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = int(round(duration_s * sr))
    t = np.arange(n, dtype=np.float64) / float(sr)
    # Warm voice-like harmonic signal so loudnorm & speech-ducking work cleanly
    sig = (
        0.25 * np.sin(2.0 * math.pi * 185.0 * t)
        + 0.14 * np.sin(2.0 * math.pi * 370.0 * t)
        + 0.08 * np.sin(2.0 * math.pi * 555.0 * t)
    )
    env = np.sin(math.pi * np.clip(t / duration_s, 0.0, 1.0)) ** 0.3
    mono = np.clip(sig * env, -0.95, 0.95)
    stereo = np.stack([mono, mono], axis=1)
    pcm = np.round(stereo * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return path


def test_static_hold_checker_flags_long_short_freeze() -> None:
    cfg = load_config()
    motion_log = [
        {"start": 0.0, "end": 0.8},
        {"start": 4.2, "end": 5.0},
    ]
    issues = check_static_holds(
        motion_log,
        duration_s=6.0,
        max_hold_s=cfg.short.max_static_hold_s,
    )
    assert len(issues) == 1
    assert issues[0].code == "long_static_hold"

    # Overlapping/continuous motion has zero static-hold issues
    continuous = [
        {"start": 0.0, "end": 2.2},
        {"start": 2.0, "end": 4.5},
        {"start": 4.5, "end": 6.0},
    ]
    assert check_static_holds(continuous, duration_s=6.0, max_hold_s=2.5) == []


def test_end_to_end_render_video_and_qa_with_contact_sheets(tmp_path: Path) -> None:
    cfg = load_config()
    audio_dir = tmp_path / "audio"
    out_dir = tmp_path / "out"
    review_dir = out_dir / "review"
    audio_dir.mkdir(parents=True, exist_ok=True)

    beats = [
        {
            "id": "b1",
            "start": 0.0,
            "end": 1.2,
            "role": "hook",
            "climax": False,
            "pause_after_s": 0.0,
        }
    ]
    words = [
        {"word": "Bright", "start": 0.05, "end": 0.35, "beat_id": "b1"},
        {"word": "polytope", "start": 0.40, "end": 0.85, "beat_id": "b1"},
    ]
    beats_json = audio_dir / "beats.json"
    words_json = audio_dir / "words.json"
    voice_wav = audio_dir / "narration_voice.wav"

    beats_json.write_text(json.dumps(beats), encoding="utf-8")
    words_json.write_text(json.dumps(words), encoding="utf-8")
    _write_synthetic_voice_wav(voice_wav, duration_s=1.2, sr=cfg.voice.sample_rate)

    scene_file = tmp_path / "scene.py"
    scene_file.write_text(
        '''
from pathlib import Path
import manimgx as m
from studio_v3.scene import StudioScene


class MiniShowcaseScene(StudioScene):
    def choreograph(self) -> None:
        # Frame-0 visible bright hero geometry
        ring = m.Circle(radius=1.4, color=self.color("gold"), stroke_width=8)
        ring.set_fill(self.color("cyan"), opacity=0.55)
        self.add(ring)
        with self.beat("b1") as b:
            b.at("polytope")
            b.play(ring.animate.scale(1.25), run_time=0.5, sfx="chime")


def render_hero_thumb(out_path: Path) -> Path:
    out_path.write_bytes(b"stub")
    return out_path
'''.lstrip(),
        encoding="utf-8",
    )

    # Verify dynamic scene loader and optional hero thumb helper
    cls = load_scene_class(scene_file)
    assert cls.__name__ == "MiniShowcaseScene"
    hero_fn = load_hero_thumb_fn(scene_file)
    assert hero_fn is not None

    # End-to-end fast render at 320x180 @ 10 fps with mixed audio
    video_mp4 = render_video(
        scene_file,
        fmt="long",
        out_dir=out_dir,
        cfg=cfg,
        workers=1,
        fps_override=10,
        width_override=320,
        height_override=180,
        mix_audio=True,
    )
    assert video_mp4.is_file()
    audio_master = out_dir / "audio_master.wav"
    assert audio_master.is_file()
    assert (out_dir / "sfx_cues.json").is_file()
    assert (out_dir / "motion_log.json").is_file()

    meta = probe_media(video_mp4)
    assert meta["width"] == 320
    assert meta["height"] == 180
    assert meta["r_frame_rate"] == "10/1"
    assert meta["sample_rate"] == 48000
    assert meta["channels"] == 2

    report = run_qa(
        video_mp4=video_mp4,
        audio_wav=audio_master,
        motion_log=out_dir / "motion_log.json",
        beats_json=beats_json,
        fmt="long",
        cfg=cfg,
        review_dir=review_dir,
        expected_width=320,
        expected_height=180,
        expected_fps=10,
    )
    assert report.passed, f"QA failed unexpectedly: {report.issues}"
    assert report.width == 320
    assert report.height == 180
    assert report.fps == "10/1"
    assert report.av_drift_ms < 20.0
    assert report.frame0_non_blank is True
    assert len(report.sheets) >= 1

    sheet_01 = review_dir / "sheet_01.png"
    assert sheet_01.is_file()
    with Image.open(sheet_01) as img:
        assert img.width > 320
        assert img.height > 180

    # Also test build_contact_sheets directly into a fresh directory
    direct_sheets = build_contact_sheets(video_mp4, beats_json, tmp_path / "sheets_direct")
    assert len(direct_sheets) == 1
    assert direct_sheets[0].name == "sheet_01.png"
    assert direct_sheets[0].is_file()


def test_short_blank_frame0_fails_qa(tmp_path: Path) -> None:
    cfg = load_config()
    audio_dir = tmp_path / "audio"
    out_dir = tmp_path / "out"
    audio_dir.mkdir(parents=True, exist_ok=True)

    beats = [
        {"id": "b1", "start": 0.0, "end": 1.0, "role": "hook", "climax": False, "pause_after_s": 0.0}
    ]
    beats_json = audio_dir / "beats.json"
    beats_json.write_text(json.dumps(beats), encoding="utf-8")
    (audio_dir / "words.json").write_text("[]", encoding="utf-8")
    voice_wav = _write_synthetic_voice_wav(audio_dir / "narration_voice.wav", duration_s=1.0)

    scene_file = tmp_path / "blank_scene.py"
    scene_file.write_text(
        '''
from studio_v3.scene import StudioScene


class BlankFrame0Scene(StudioScene):
    def choreograph(self) -> None:
        with self.beat("b1") as b:
            b.hold()
'''.lstrip(),
        encoding="utf-8",
    )

    video_mp4 = render_video(
        scene_file,
        fmt="short",
        out_dir=out_dir,
        cfg=cfg,
        workers=1,
        fps_override=10,
        width_override=180,
        height_override=320,
        mix_audio=True,
    )
    report = run_qa(
        video_mp4=video_mp4,
        audio_wav=out_dir / "audio_master.wav",
        motion_log=out_dir / "motion_log.json",
        beats_json=beats_json,
        fmt="short",
        cfg=cfg,
        review_dir=out_dir / "review",
        expected_width=180,
        expected_height=320,
        expected_fps=10,
    )
    assert report.frame0_non_blank is False
    assert report.passed is False
    assert any(i.code == "frame0_blank" and i.severity == "error" for i in report.issues)


def test_geometry_checker_catches_edge_clipping_and_text_overlap() -> None:
    cfg = load_config()
    # Reproduces the exact screenshot bugs: ACT II pill clipped off left edge
    # and overlapping "5 Features (x)" / "Sparsity: 0%" badge.
    geometry_log = [
        {
            "t": 152.0,
            "beat_id": "u3_b1",
            "objects": [
                {"label": "act_pill", "kind": "badge", "box_px": [-45.0, 20.0, 720.0, 95.0]},
                {"label": "features_lbl", "kind": "text", "box_px": [380.0, 72.0, 620.0, 118.0]},
                {"label": "sparsity_badge", "kind": "badge", "box_px": [640.0, 35.0, 1280.0, 110.0]},
            ],
        },
        # Repeated snapshot in the same beat should be deduplicated
        {
            "t": 153.5,
            "beat_id": "u3_b1",
            "objects": [
                {"label": "act_pill", "kind": "badge", "box_px": [-45.0, 20.0, 720.0, 95.0]},
                {"label": "features_lbl", "kind": "text", "box_px": [380.0, 72.0, 620.0, 118.0]},
                {"label": "sparsity_badge", "kind": "badge", "box_px": [640.0, 35.0, 1280.0, 110.0]},
            ],
        },
    ]
    issues = check_geometry_layout(geometry_log, 1920, 1080, "long", cfg.safe_zone)
    codes = [i.code for i in issues]
    assert "edge_clipped" in codes
    assert "text_overlap" in codes
    assert all(i.severity == "error" for i in issues if i.code in ("edge_clipped", "text_overlap"))
    # Deduplicated across both snapshots: 1 edge_clipped (act_pill) + 2 text_overlap
    # (act_pill<->features_lbl AND the 10% act_pill<->sparsity_badge overlap now caught at >= 5%)
    assert codes.count("edge_clipped") == 1
    assert codes.count("text_overlap") == 2


def test_geometry_checker_catches_mobile_danger_zone() -> None:
    cfg = load_config()
    geometry_log = [
        {
            "t": 12.0,
            "beat_id": "s_b2",
            "objects": [
                # Below safe_zone.bottom (1520)
                {"label": "bottom_caption", "kind": "text", "box_px": [120.0, 1490.0, 800.0, 1580.0]},
                # In the right rail (x1 > 910 and y1 > 960)
                {"label": "rail_badge", "kind": "badge", "box_px": [760.0, 920.0, 960.0, 1020.0]},
                # Above safe_zone.top (190)
                {"label": "top_badge", "kind": "badge", "box_px": [120.0, 100.0, 500.0, 180.0]},
            ],
        }
    ]
    issues = check_geometry_layout(geometry_log, 1080, 1920, "short", cfg.safe_zone)
    danger_issues = [i for i in issues if i.code == "mobile_danger_zone"]
    assert len(danger_issues) == 3
    assert all(i.severity == "error" for i in danger_issues)
    assert any("bottom_caption" in i.detail for i in danger_issues)
    assert any("rail_badge" in i.detail for i in danger_issues)
    assert any("top_badge" in i.detail for i in danger_issues)


def test_geometry_checker_clean_layout_returns_zero_issues() -> None:
    cfg = load_config()
    geometry_log = [
        {
            "t": 5.0,
            "beat_id": "b1",
            "objects": [
                # Decor overlapping text & clipped off edge should be ignored
                {"label": "bg_glow", "kind": "decor", "box_px": [-100.0, -100.0, 2000.0, 1200.0]},
                # Degenerate zero-width box should be ignored
                {"label": "empty_box", "kind": "text", "box_px": [100.0, 100.0, 100.0, 140.0]},
                # Clean non-overlapping foreground elements
                {"label": "title", "kind": "text", "box_px": [80.0, 48.0, 920.0, 118.0]},
                {"label": "diagram_left", "kind": "diagram", "box_px": [120.0, 200.0, 880.0, 900.0]},
                {"label": "diagram_right", "kind": "diagram", "box_px": [1000.0, 200.0, 1800.0, 900.0]},
                {"label": "legend_badge", "kind": "badge", "box_px": [1320.0, 48.0, 1820.0, 118.0]},
            ],
        }
    ]
    issues = check_geometry_layout(geometry_log, 1920, 1080, "long", cfg.safe_zone)
    assert issues == []


def test_geometry_checker_catches_low_contrast_text_and_shapes() -> None:
    cfg = load_config()
    low_contrast_log = [
        {
            "t": 586.0,
            "beat_id": "u5_b4",
            "objects": [
                {
                    "label": "dim_payoff_text",
                    "kind": "text",
                    "box_px": [240.0, 880.0, 1680.0, 950.0],
                    "color_hex": "#3A4252",
                    "opacity": 1.0,
                    "contrast_ratio": 2.1,
                },
                {
                    "label": "dim_polytope",
                    "kind": "diagram",
                    "box_px": [560.0, 200.0, 1360.0, 780.0],
                    "color_hex": "#2A3447",
                    "opacity": 0.6,
                    "contrast_ratio": 1.8,
                },
                {
                    "label": "bg_glow",
                    "kind": "decor",
                    "box_px": [0.0, 0.0, 1920.0, 1080.0],
                    "contrast_ratio": 1.1,
                },
            ],
        },
        # Repeated snapshot in the same beat should be deduplicated
        {
            "t": 587.0,
            "beat_id": "u5_b4",
            "objects": [
                {
                    "label": "dim_payoff_text",
                    "kind": "text",
                    "box_px": [240.0, 880.0, 1680.0, 950.0],
                    "color_hex": "#3A4252",
                    "opacity": 1.0,
                    "contrast_ratio": 2.1,
                },
                {
                    "label": "dim_polytope",
                    "kind": "diagram",
                    "box_px": [560.0, 200.0, 1360.0, 780.0],
                    "color_hex": "#2A3447",
                    "opacity": 0.6,
                    "contrast_ratio": 1.8,
                },
            ],
        },
    ]
    issues = check_geometry_layout(low_contrast_log, 1920, 1080, "long", cfg.safe_zone)
    low_issues = [i for i in issues if i.code == "low_contrast"]
    assert len(low_issues) == 2
    assert all(i.severity == "error" for i in low_issues)
    assert any("dim_payoff_text" in i.detail for i in low_issues)
    assert any("dim_polytope" in i.detail for i in low_issues)

    crisp_log = [
        {
            "t": 586.0,
            "beat_id": "u5_b4",
            "objects": [
                {
                    "label": "crisp_payoff_text",
                    "kind": "text",
                    "box_px": [240.0, 880.0, 1680.0, 950.0],
                    "color_hex": "#F0F4FA",
                    "opacity": 1.0,
                    "contrast_ratio": 16.5,
                },
                {
                    "label": "crisp_polytope",
                    "kind": "diagram",
                    "box_px": [560.0, 200.0, 1360.0, 780.0],
                    "color_hex": "#4FD1C5",
                    "opacity": 1.0,
                    "contrast_ratio": 5.2,
                },
            ],
        }
    ]
    assert check_geometry_layout(crisp_log, 1920, 1080, "long", cfg.safe_zone) == []


def test_run_qa_fails_when_geometry_log_has_layout_error(tmp_path: Path, monkeypatch) -> None:
    cfg = load_config()
    out_dir = tmp_path / "out"
    review_dir = out_dir / "review"
    out_dir.mkdir(parents=True, exist_ok=True)

    video_mp4 = out_dir / "video.mp4"
    audio_wav = out_dir / "audio_master.wav"
    motion_log = out_dir / "motion_log.json"
    beats_json = tmp_path / "beats.json"
    geom_log = out_dir / "geometry_log.json"

    video_mp4.write_bytes(b"fake")
    audio_wav.write_bytes(b"fake")
    motion_log.write_text(json.dumps([{"start": 0.0, "end": 2.0}]), encoding="utf-8")
    beats_json.write_text("[]", encoding="utf-8")
    geom_log.write_text(
        json.dumps(
            [
                {
                    "t": 1.0,
                    "beat_id": "b1",
                    "objects": [
                        {"label": "clipped_pill", "kind": "badge", "box_px": [-20.0, 40.0, 400.0, 100.0]},
                    ],
                }
            ]
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "studio_v3.qa.probe_media",
        lambda p: {
            "width": 1920,
            "height": 1080,
            "r_frame_rate": "60/1",
            "video_duration": 2.0,
            "duration": 2.0,
            "audio_duration": 2.0,
        },
    )
    monkeypatch.setattr("studio_v3.qa._check_frame0_non_blank", lambda p: (True, 20.0, 0.2))
    monkeypatch.setattr("studio_v3.qa.build_contact_sheets", lambda *a, **kw: [])

    report = run_qa(video_mp4, audio_wav, motion_log, beats_json, "long", cfg, review_dir)
    assert report.passed is False
    assert any(i.code == "edge_clipped" and i.severity == "error" for i in report.issues)


def test_geometry_checker_catches_box_overflow_and_small_corner_overlap() -> None:
    cfg = load_config()
    geometry_log = [
        {
            "t": 2.0,
            "beat_id": "b1",
            "objects": [
                {
                    "label": "cramped_badge",
                    "kind": "badge",
                    "box_px": [100.0, 100.0, 400.0, 180.0],
                    "text_overflows_box": True,
                    "box_padding_px": -4.2,
                },
                # 6% overlap against corner_neighbor:
                # smaller box area = 200*100 = 20000; overlap 40x30 = 1200 (6.0% >= 5%)
                {
                    "label": "corner_neighbor",
                    "kind": "text",
                    "box_px": [360.0, 150.0, 560.0, 250.0],
                },
            ],
        }
    ]
    issues = check_geometry_layout(geometry_log, 1920, 1080, "long", cfg.safe_zone)
    codes = {i.code for i in issues}
    assert "text_overflows_box" in codes
    assert "text_overlap" in codes
    assert all(i.severity == "error" for i in issues)


