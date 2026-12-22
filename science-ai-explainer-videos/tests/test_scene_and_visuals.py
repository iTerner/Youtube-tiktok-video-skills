"""Tests for studio_v3.scene and studio_v3.visuals."""

from __future__ import annotations

import json
from pathlib import Path

import manimgx as m
import numpy as np
import pytest

from studio_v3.config import load_config
from studio_v3.scene import StudioScene, build_radial_obsidian_backdrop
from studio_v3.visuals import (
    ClosingMotif,
    DomainColorField,
    EquationMorph,
    FocusDimmer,
    LiveCounter,
    MatrixHeatmap,
    ParticleField,
    PhasorChain,
    ProbabilityBars,
    SpiralLattice,
    SplitDomainCodomain,
    Surface3DOrbit,
    VectorFieldFlow,
    glow,
    make_badge,
)


def test_radial_obsidian_backdrop_builds_for_long_and_short():
    cfg = load_config()
    bg_long = build_radial_obsidian_backdrop(cfg, "long", grid_opacity=0.08)
    bg_short = build_radial_obsidian_backdrop(cfg, "short", grid_opacity=0.06)
    assert isinstance(bg_long, m.VGroup)
    assert isinstance(bg_short, m.VGroup)
    assert bg_long.z_index == -100
    assert bg_short.z_index == -100
    assert len(bg_long) >= 3


def test_studio_scene_helpers_color_and_coordinates():
    cfg = load_config()
    m.config.pixel_width, m.config.pixel_height, m.config.frame_rate = 320, 180, 10
    sc = StudioScene(cfg=cfg, fmt="long", color_map={"prime": "cyan", "custom": "#123456"})

    assert sc.color("prime") == cfg.color("cyan")
    assert sc.color("custom") == "#123456"
    assert sc.color("gold") == cfg.color("gold")
    assert sc.color("#ABCDEF") == "#ABCDEF"

    center = sc.px_to_scene(cfg.long.width / 2.0, cfg.long.height / 2.0)
    assert np.allclose(center, [0.0, 0.0, 0.0], atol=1e-6)

    top_left = sc.px_to_scene(0.0, 0.0)
    assert top_left[0] < 0.0 and top_left[1] > 0.0

    unit_h = sc.scene_units(cfg.long.height)
    assert np.isclose(unit_h, float(m.config.frame_height), atol=1e-5)


def test_studio_scene_syncs_beat_clamps_runtime_and_logs_sfx_and_motion(tmp_path: Path):
    beats = [
        {"id": "b1", "start": 0.0, "end": 1.0, "role": "hook", "climax": False, "pause_after_s": 0.0},
        {"id": "b2", "start": 1.0, "end": 1.8, "role": "climax", "climax": True, "pause_after_s": 0.0},
    ]
    words = [
        {"word": "Prime", "start": 0.10, "end": 0.30, "beat_id": "b1"},
        {"word": "spiral!", "start": 0.35, "end": 0.65, "beat_id": "b1"},
        {"word": "Hidden", "start": 1.10, "end": 1.30, "beat_id": "b2"},
        {"word": "law", "start": 1.35, "end": 1.60, "beat_id": "b2"},
    ]
    (tmp_path / "beats.json").write_text(json.dumps(beats), encoding="utf-8")
    (tmp_path / "words.json").write_text(json.dumps(words), encoding="utf-8")

    observed: dict[str, float] = {}

    class DemoScene(StudioScene):
        def choreograph(self) -> None:
            with self.beat("b1") as b:
                dot = m.Dot(color=self.color("feature"))
                t_at = b.at("spiral")
                observed["b1_at"] = t_at
                # Graceful miss when strict=False
                b.at("nonexistent phrase")
                # Strict miss raises ValueError
                with pytest.raises(ValueError):
                    b.at("nonexistent phrase", strict=True)
                b.play(m.FadeIn(dot), run_time=0.25, sfx="chime", sfx_intensity=0.8)
                observed["b1_rem_before_exit"] = b.remaining
            observed["after_b1"] = float(self.time)

            with self.beat("b2") as b:
                b.at("hidden law")
                b.sfx("tick", intensity=0.6)
                # Intentionally request run_time longer than remaining to test clamping
                b.play(self.camera.frame.animate.scale(0.95), run_time=5.0, sfx="whoosh")
            observed["after_b2"] = float(self.time)

    cfg = load_config()
    m.config.pixel_width, m.config.pixel_height, m.config.frame_rate = 320, 180, 10
    sc = DemoScene(
        cfg=cfg,
        fmt="long",
        beats_path=tmp_path / "beats.json",
        words_path=tmp_path / "words.json",
        out_dir=tmp_path,
        color_map={"feature": "gold"},
    )
    frames: list[int] = []
    sc.render(frames=lambda f: frames.append(f.index))

    assert len(frames) >= 10
    assert frames[-1] >= 16
    assert observed["b1_at"] >= 0.35
    assert np.isclose(observed["after_b1"], 1.0, atol=0.11)
    assert np.isclose(observed["after_b2"], 1.8, atol=0.11)

    cues = json.loads((tmp_path / "sfx_cues.json").read_text(encoding="utf-8"))
    assert [c["kind"] for c in cues] == ["chime", "tick", "whoosh"]
    assert cues[0]["intensity"] == 0.8

    motion = json.loads((tmp_path / "motion_log.json").read_text(encoding="utf-8"))
    assert len(motion) == 2
    assert motion[0]["beat_id"] == "b1"
    assert motion[1]["beat_id"] == "b2"
    assert motion[1]["end"] <= 1.91


def test_coupled_visual_primitives_build_and_update():
    t = m.ValueTracker(0.5)
    pitch = m.ValueTracker(0.55)

    g = glow(m.Circle(radius=0.8, color="#4CC9F0"))
    assert isinstance(g, m.VGroup)
    assert len(g) == 2

    phasor = PhasorChain(
        lambda v: [complex(1.0, 0.0), complex(0.5 * np.cos(v), 0.5 * np.sin(v))],
        t,
    )
    assert isinstance(phasor, m.Mobject)

    split_h = SplitDomainCodomain(lambda z, a: z * (1 - a) + (z * z) * a, t, layout="horizontal")
    split_v = SplitDomainCodomain(lambda z, a: z * (1 - a) + (z * z) * a, t, layout="vertical")
    assert isinstance(split_h, m.VGroup) and len(split_h) == 2
    assert isinstance(split_v, m.VGroup) and len(split_v) == 2

    dcf = DomainColorField(lambda z: z * z - 1.0, resolution=32, width=3.5)
    assert isinstance(dcf, m.ImageMobject)
    assert np.isclose(dcf.width, 3.5, atol=0.05)

    spiral = SpiralLattice(40, lambda n: n in {2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37}, t)
    assert isinstance(spiral, m.Mobject)

    particles = ParticleField(lambda v: np.array([[v, 0.0], [-v, 0.5], [0.0, -v]]), t)
    assert isinstance(particles, m.Mobject)

    surface = Surface3DOrbit(lambda u, v: 0.4 * (u * u - v * v), t, pitch, grid=6)
    assert isinstance(surface, m.Mobject)

    vfield = VectorFieldFlow(lambda x, y, v: (-y, x + 0.1 * v), t, bounds=(-2, 2, -1, 1), step=1.0)
    assert isinstance(vfield, m.Mobject)

    counter = LiveCounter(t, prefix="n = ", suffix="%", decimals=1)
    assert isinstance(counter, m.Mobject)

    heatmap = MatrixHeatmap(lambda v: np.array([[v, -v, 0.2], [-0.4, v, 0.8], [0.1, 0.3, -v]]), t, rows=3, cols=3)
    assert isinstance(heatmap, m.Mobject)

    bars = ProbabilityBars(lambda v: [v, 1.0 - v], ["A", "B"], t)
    assert isinstance(bars, m.Mobject)

    # EquationMorph with lightweight Tex/VMobject fallback check
    src = m.VGroup(m.Dot())
    dst = m.VGroup(m.Dot())
    morph = EquationMorph(src, dst, color_map={"x": "#4CC9F0"})
    assert isinstance(morph, m.Animation)

    a_mob = m.Circle()
    b_mob = m.Square()
    c_mob = m.Dot()
    dim_anims = FocusDimmer(a_mob, [b_mob, c_mob], opacity=0.22)
    assert len(dim_anims) == 3

    motif = ClosingMotif()
    assert isinstance(motif, m.VGroup)
    assert len(motif) >= 3

    # Trigger ValueTracker change and verify updaters run without error
    t.set_value(0.85)
    for mob in (phasor, split_h[1], spiral, particles, surface, vfield, counter, heatmap, bars):
        mob.update()


def test_clamp_to_frame_prevents_left_and_top_edge_clipping(tmp_path: Path):
    beats = [{"id": "b1", "start": 0.0, "end": 0.6, "role": "hook", "climax": False, "pause_after_s": 0.0}]
    (tmp_path / "beats.json").write_text(json.dumps(beats), encoding="utf-8")
    (tmp_path / "words.json").write_text("[]", encoding="utf-8")

    class ClipTestScene(StudioScene):
        def choreograph(self) -> None:
            with self.beat("b1") as b:
                lbl = m.Text("ACT II · THE 2D TOY SANDBOX & ReLU FILTER", font_size=36)
                lbl.move_to(self.px_to_scene(80, 30))  # intentionally off left & top edges
                self.clamp_to_frame(lbl, margin_px=48)
                self.tag_role(lbl, "badge", "act_header")
                b.play(m.FadeIn(lbl), run_time=0.2)

    cfg = load_config()
    m.config.pixel_width, m.config.pixel_height, m.config.frame_rate = 1920, 1080, 10
    sc = ClipTestScene(
        cfg=cfg,
        fmt="long",
        beats_path=tmp_path / "beats.json",
        words_path=tmp_path / "words.json",
        out_dir=tmp_path,
    )
    sc.render(frames=lambda f: None)
    geom_path = tmp_path / "geometry_log.json"
    assert geom_path.exists()
    geom = json.loads(geom_path.read_text(encoding="utf-8"))
    assert len(geom) >= 1
    boxes = [obj["box_px"] for snap in geom for obj in snap["objects"] if obj["label"] == "act_header"]
    assert boxes
    assert all(
        b[0] >= 40.0 and b[1] >= 40.0 and b[2] <= 1880.0 and b[3] <= 1040.0 and b[2] > b[0] and b[3] > b[1]
        for b in boxes
    )


def test_show_chapter_card_leaves_zero_lingering_objects(tmp_path: Path):
    beats = [{"id": "b1", "start": 0.0, "end": 1.2, "role": "hook", "climax": False, "pause_after_s": 0.0}]
    (tmp_path / "beats.json").write_text(json.dumps(beats), encoding="utf-8")
    (tmp_path / "words.json").write_text("[]", encoding="utf-8")

    observed_mobjects: list[int] = []

    class ChapterCardScene(StudioScene):
        def choreograph(self) -> None:
            with self.beat("b1") as b:
                self.show_chapter_card("ACT II", "The 2D Toy Sandbox", b, duration=1.0, accent="cyan")
                foreground = [
                    mob for mob in self.mobjects
                    if mob is not self.backdrop and mob is not self.camera.frame
                ]
                observed_mobjects.append(len(foreground))

    cfg = load_config()
    m.config.pixel_width, m.config.pixel_height, m.config.frame_rate = 320, 180, 10
    sc = ChapterCardScene(
        cfg=cfg,
        fmt="long",
        beats_path=tmp_path / "beats.json",
        words_path=tmp_path / "words.json",
        out_dir=tmp_path,
    )
    sc.render(frames=lambda f: None)
    assert observed_mobjects == [0]
    geom = json.loads((tmp_path / "geometry_log.json").read_text(encoding="utf-8"))
    assert len(geom) >= 1
    # Final snapshot at beat exit has zero visible chapter card objects
    assert geom[-1]["objects"] == []


def test_geometry_log_auto_classifies_and_skips_decor(tmp_path: Path):
    beats = [{"id": "b1", "start": 0.0, "end": 0.6, "role": "dig", "climax": False, "pause_after_s": 0.0}]
    (tmp_path / "beats.json").write_text(json.dumps(beats), encoding="utf-8")
    (tmp_path / "words.json").write_text("[]", encoding="utf-8")

    class ClassifyScene(StudioScene):
        def choreograph(self) -> None:
            with self.beat("b1") as b:
                txt = m.Text("Hello", font_size=28).move_to([-2.0, 1.5, 0.0])
                badge = m.VGroup(
                    m.RoundedRectangle(width=2.4, height=0.7, corner_radius=0.15),
                    m.Text("Badge", font_size=24),
                ).move_to([2.0, 1.5, 0.0])
                diag = m.Circle(radius=0.8).move_to([0.0, -1.0, 0.0])
                decor = m.Circle(radius=2.5).move_to([0.0, 0.0, 0.0])
                self.tag_role(decor, "decor", "ambient_ring")
                b.play(m.FadeIn(txt), m.FadeIn(badge), m.FadeIn(diag), m.FadeIn(decor), run_time=0.2)

    cfg = load_config()
    m.config.pixel_width, m.config.pixel_height, m.config.frame_rate = 320, 180, 10
    sc = ClassifyScene(
        cfg=cfg,
        fmt="long",
        beats_path=tmp_path / "beats.json",
        words_path=tmp_path / "words.json",
        out_dir=tmp_path,
    )
    sc.render(frames=lambda f: None)
    geom = json.loads((tmp_path / "geometry_log.json").read_text(encoding="utf-8"))
    last_objs = geom[-1]["objects"]
    kinds = {o["kind"] for o in last_objs}
    labels = {o["label"] for o in last_objs}
    assert kinds == {"text", "badge", "diagram"}
    assert "ambient_ring" not in labels
    for o in last_objs:
        x0, y0, x1, y1 = o["box_px"]
        assert x1 > x0 and y1 > y0


def test_geometry_log_records_contrast_and_catches_dark_text(tmp_path: Path):
    beats = [{"id": "b1", "start": 0.0, "end": 0.6, "role": "dig", "climax": False, "pause_after_s": 0.0}]
    (tmp_path / "beats.json").write_text(json.dumps(beats), encoding="utf-8")
    (tmp_path / "words.json").write_text("[]", encoding="utf-8")

    class ContrastScene(StudioScene):
        def choreograph(self) -> None:
            with self.beat("b1") as b:
                dark_txt = m.Text("Dark label", font_size=28, color="#3A4252").move_to([-2.0, 1.5, 0.0])
                bright_txt = m.Text("Bright label", font_size=28, color="#F0F4FA").move_to([2.0, 1.5, 0.0])
                badge = m.VGroup(
                    m.RoundedRectangle(
                        width=2.6,
                        height=0.75,
                        corner_radius=0.15,
                        fill_color="#070D1D",
                        fill_opacity=0.92,
                        stroke_color="#4CC9F0",
                        stroke_width=2.0,
                    ),
                    m.Text("Crisp badge", font_size=24, color="#F0F4FA"),
                ).move_to([0.0, -1.2, 0.0])
                self.tag_role(dark_txt, "text", "dark_lbl")
                self.tag_role(bright_txt, "text", "bright_lbl")
                self.tag_role(badge, "badge", "crisp_badge")
                b.play(m.FadeIn(dark_txt), m.FadeIn(bright_txt), m.FadeIn(badge), run_time=0.2)

    cfg = load_config()
    m.config.pixel_width, m.config.pixel_height, m.config.frame_rate = 320, 180, 10
    sc = ContrastScene(
        cfg=cfg,
        fmt="long",
        beats_path=tmp_path / "beats.json",
        words_path=tmp_path / "words.json",
        out_dir=tmp_path,
    )
    sc.render(frames=lambda f: None)
    geom = json.loads((tmp_path / "geometry_log.json").read_text(encoding="utf-8"))
    by_label = {o["label"]: o for o in geom[-1]["objects"]}

    assert set(by_label) == {"dark_lbl", "bright_lbl", "crisp_badge"}
    for obj in by_label.values():
        assert "color_hex" in obj and obj["color_hex"].startswith("#")
        assert "opacity" in obj and 0.0 < obj["opacity"] <= 1.0
        assert "contrast_ratio" in obj and obj["contrast_ratio"] >= 1.0

    assert by_label["dark_lbl"]["color_hex"] == "#3A4252"
    assert by_label["dark_lbl"]["contrast_ratio"] < 2.5

    assert by_label["bright_lbl"]["color_hex"] == "#F0F4FA"
    assert by_label["bright_lbl"]["contrast_ratio"] > 15.0

    # Badge skips dark #070D1D background fill and reports crisp text/border contrast
    assert by_label["crisp_badge"]["color_hex"] != "#070D1D"
    assert by_label["crisp_badge"]["contrast_ratio"] > 15.0


def test_fast_entrance_fadein_guard_in_long_play(tmp_path: Path):
    beats = [{"id": "b1", "start": 0.0, "end": 5.5, "role": "climax", "climax": True, "pause_after_s": 0.0}]
    (tmp_path / "beats.json").write_text(json.dumps(beats), encoding="utf-8")
    (tmp_path / "words.json").write_text("[]", encoding="utf-8")

    captured: dict[str, m.FadeIn] = {}

    class LongPlayFadeScene(StudioScene):
        def choreograph(self) -> None:
            with self.beat("b1") as b:
                tracker = m.ValueTracker(0.0)
                lbl = m.Text("Payoff", font_size=32, color="#F0F4FA")
                fade_anim = m.FadeIn(lbl)
                captured["fade"] = fade_anim
                b.play(
                    fade_anim,
                    tracker.animate.set_value(1.0),
                    run_time=5.0,
                    rate_func=m.linear,
                )

    cfg = load_config()
    m.config.pixel_width, m.config.pixel_height, m.config.frame_rate = 160, 90, 5
    sc = LongPlayFadeScene(
        cfg=cfg,
        fmt="long",
        beats_path=tmp_path / "beats.json",
        words_path=tmp_path / "words.json",
        out_dir=tmp_path,
    )
    sc.render(frames=lambda f: None)
    fade_anim = captured["fade"]
    assert fade_anim.rate_func(0.25) >= 0.99
    assert fade_anim.rate_func(0.0) == 0.0


def test_make_badge_frame0_snapshot_and_overflow_detection(tmp_path: Path):
    beats = [{"id": "b1", "start": 0.0, "end": 0.6, "role": "hook", "climax": False, "pause_after_s": 0.0}]
    (tmp_path / "beats.json").write_text(json.dumps(beats), encoding="utf-8")
    (tmp_path / "words.json").write_text("[]", encoding="utf-8")

    class BadgeScene(StudioScene):
        def choreograph(self) -> None:
            f0_badge = make_badge(
                "QUANTUM TUNNELING IN THE SUN",
                font_size=28,
                max_width=5.5,
                pad_x=0.34,
                pad_y=0.18,
            ).move_to([-2.0, 1.5, 0.0])
            self.tag_role(f0_badge, "badge", "good_badge")
            self.add(f0_badge)

            tight_box = m.RoundedRectangle(
                width=0.9,
                height=0.5,
                corner_radius=0.1,
                fill_color="#09132B",
                fill_opacity=0.9,
                stroke_color="#FF5964",
                stroke_width=2.0,
            )
            overflow_lbl = m.Text("WAY TOO WIDE FOR BOX", font_size=28, color="#F8FAFC")
            bad_badge = m.VGroup(tight_box, overflow_lbl).move_to([2.0, -1.5, 0.0])
            self.tag_role(bad_badge, "badge", "bad_badge")
            self.add(bad_badge)

            with self.beat("b1") as b:
                b.hold()

    cfg = load_config()
    m.config.pixel_width, m.config.pixel_height, m.config.frame_rate = 1920, 1080, 10
    sc = BadgeScene(
        cfg=cfg,
        fmt="long",
        beats_path=tmp_path / "beats.json",
        words_path=tmp_path / "words.json",
        out_dir=tmp_path,
    )
    sc.render(frames=lambda f: None)
    geom = json.loads((tmp_path / "geometry_log.json").read_text(encoding="utf-8"))
    # Frame-0 snapshot captured on entry to b1 before any play() call
    assert geom[0]["beat_id"] == "b1:start"
    by_label = {o["label"]: o for o in geom[0]["objects"]}
    assert by_label["good_badge"]["text_overflows_box"] is False
    assert by_label["good_badge"]["box_padding_px"] >= 3.0
    assert by_label["bad_badge"]["text_overflows_box"] is True
    assert by_label["bad_badge"]["box_padding_px"] < 0.0
