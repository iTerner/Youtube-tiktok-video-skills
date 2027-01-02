from chess_videos.v2.pipeline.camera_director import (
    classify_beat_shot,
    fit_zoom_for_squares,
    max_safe_offset,
    plan_camera_shots,
    square_to_world,
)
from chess_videos.v2.pipeline.script_schema import BannerSpec, BeatSpec


def test_edge_clamping_never_exposes_dark_void():
    # Law 2: At zoom 1.0, offset MUST be (0.0, 0.0) so no dark void is exposed.
    max_x_1, max_z_1 = max_safe_offset(1.0)
    assert max_x_1 == 0.0
    assert max_z_1 == 0.0

    # At zoom 1.35, |target_x| <= 1.17 so board border never pulls inward.
    max_x_135, max_z_135 = max_safe_offset(1.35)
    assert max_x_135 <= 1.17
    assert max_x_135 == round((8.4 - 8.2 / 1.35) / 2.0, 3)
    assert max_z_135 == round((8.4 - 8.2 / 1.35) / 2.0 + 0.45, 3)

    # Fitting a right-side cluster at zoom 1.35 must respect max_safe_offset(z)
    tx, tz, z = fit_zoom_for_squares(["g6", "g7"], perspective="white", desired_zoom=1.35)
    lim_x, lim_z = max_safe_offset(z)
    assert abs(tx) <= lim_x + 1e-9
    assert abs(tz) <= lim_z + 1e-9
    assert z > 1.0

    # Wide request (desired_zoom <= 1.0) always clamps to (0.0, 0.0, 1.0)
    assert fit_zoom_for_squares(["g6", "g7"], perspective="white", desired_zoom=1.0) == (0.0, 0.0, 1.0)


def test_safe_frame_invariant_reduces_zoom_when_wide_arrows_present():
    # Law 5: Wide cross-board arrows a8 + g2 force fallback to wide (0.0, 0.0, 1.0)
    tx, tz, z = fit_zoom_for_squares(["e4", "a8", "g2"], perspective="white", desired_zoom=1.44)
    assert (tx, tz, z) == (0.0, 0.0, 1.0)

    # Tall vertical span (g8->f6 + d2->d3) steps zoom down from 1.44 so 100% of squares fit
    tx_v, tz_v, z_v = fit_zoom_for_squares(
        ["g8", "f6", "d2", "d3"], perspective="white", desired_zoom=1.44
    )
    assert 1.15 <= z_v < 1.44
    half_w = 4.0 / z_v - 0.65
    half_h = 5.2 / z_v - 0.65
    for sq in ["g8", "f6", "d2", "d3"]:
        x, z_sq = square_to_world(sq, "white")
        assert abs(x - tx_v) <= half_w + 1e-6
        assert abs(z_sq - tz_v) <= half_h + 1e-6

    # Tight central sacrifice (f3 -> e5) keeps full 1.44x zoom
    tx_c, tz_c, z_c = fit_zoom_for_squares(["f3", "e5"], perspective="white", desired_zoom=1.44)
    assert z_c == 1.44
    assert abs(tx_c) <= max_safe_offset(z_c)[0] + 1e-9


def test_shot_classifier_defaults_wide_for_opening_and_mystery_and_zooms_sacrifice_and_king_hunt():
    # Law 1: Opening ply < 2 stays wide (establish)
    b_open = BeatSpec(say="e4 e5.", moves=["e4", "e5"])
    assert classify_beat_shot(b_open, beat_start_ply=0, has_check=False, has_mate=False) == "establish"

    # Law 1: Mystery banner stays wide (establish)
    b_myst = BeatSpec(
        say="Can you spot the tactic?",
        moves=[],
        banner=BannerSpec(text="???", color="mystery", slot="top"),
    )
    assert classify_beat_shot(b_myst, beat_start_ply=4, has_check=False, has_mate=False) == "establish"

    # Law 1: Rewind stays wide (establish)
    b_rewind = BeatSpec(say="Let's rewind.", rewind_plies=1, moves=["d6"])
    assert classify_beat_shot(b_rewind, beat_start_ply=4, has_check=False, has_mate=False) == "establish"

    # Law 1: Quiet mid-game beat without check/badge/banner/camera stays wide (establish)
    b_quiet = BeatSpec(say="They take on e4.", moves=["dxe4"])
    assert classify_beat_shot(b_quiet, beat_start_ply=4, has_check=False, has_mate=False) == "establish"

    # Law 3: Brilliant/blunder badge -> sacrifice_focus (1.44x)
    b_sac = BeatSpec(say="Knight takes e5!", moves=["Nxe5"], move_badges={"Nxe5": "!!"})
    assert classify_beat_shot(b_sac, beat_start_ply=4, has_check=False, has_mate=False) == "sacrifice_focus"

    # Law 3: Check or red/green tactical banner -> king_hunt (1.34x)
    b_chk = BeatSpec(say="Queen h5 check!", moves=["Qh5+"])
    assert classify_beat_shot(b_chk, beat_start_ply=6, has_check=True, has_mate=False) == "king_hunt"

    # Law 3: Mate or hover_mate -> checkmate_hero
    b_mate = BeatSpec(say="Checkmate!", moves=["Qxf7#"], hover_mate=True)
    assert classify_beat_shot(b_mate, beat_start_ply=6, has_check=True, has_mate=True) == "checkmate_hero"

    # Explicit BeatSpec.shot_type overrides heuristics
    b_override = BeatSpec(say="Forced zoom.", moves=["e4"], shot_type="sacrifice_focus")
    assert classify_beat_shot(b_override, beat_start_ply=0, has_check=False, has_mate=False) == "sacrifice_focus"


def test_hysteresis_merges_adjacent_similar_shots_without_fidgeting():
    # Law 4: Two consecutive similar king_hunt beats near e5/f6 merge into ONE steady shot
    contexts = [
        {
            "beat": BeatSpec(say="e4 e5.", moves=["e4", "e5"]),
            "t0": 2.2,
            "t1": 4.0,
            "beat_start_ply": 0,
            "active_squares": ["e2", "e4", "e7", "e5"],
            "focus_sq": "e5",
            "has_check": False,
            "has_mate": False,
            "hover_mate_info": None,
        },
        {
            "beat": BeatSpec(say="Check on e5!", moves=["Qe5+"]),
            "t0": 4.2,
            "t1": 6.0,
            "beat_start_ply": 4,
            "active_squares": ["e4", "e5"],
            "focus_sq": "e5",
            "has_check": True,
            "has_mate": False,
            "hover_mate_info": None,
        },
        {
            "beat": BeatSpec(say="Another check on f5!", moves=["Qf5+"]),
            "t0": 6.2,
            "t1": 8.2,
            "beat_start_ply": 6,
            "active_squares": ["e5", "f5"],
            "focus_sq": "f5",
            "has_check": True,
            "has_mate": False,
            "hover_mate_info": None,
        },
        {
            "beat": BeatSpec(say="Checkmate!", moves=["Qxf7#"], hover_mate=True),
            "t0": 8.4,
            "t1": 10.6,
            "beat_start_ply": 8,
            "active_squares": ["f6", "f7"],
            "focus_sq": "f7",
            "has_check": True,
            "has_mate": True,
            "hover_mate_info": {
                "t_hover": 9.15,
                "t_slam": 10.38,
                "t_end": 10.52,
                "to_sq": "f7",
            },
        },
    ]

    shots = plan_camera_shots(contexts, perspective="white", hook_end=2.0)

    # Hook + beat_0 merged into 1 wide shot; beat_1 + beat_2 merged into 1 king_hunt shot;
    # hover_mate + mate_low stay distinct (never merged) -> total 4 shots.
    assert len(shots) == 4
    assert shots[0].preset == "wide"
    assert shots[0].t_start == 0.0
    assert shots[0].t_end == 4.2

    assert shots[1].zoom == 1.34
    assert shots[1].t_start == 4.05
    assert shots[1].t_end == 8.4
    assert shots[1].yaw_deg == 0.0

    assert shots[2].preset == "hover_mate"
    assert shots[2].zoom == 1.62
    assert shots[2].pitch_deg == 32.0

    assert shots[3].preset == "mate_low"
    assert shots[3].pitch_deg == 24.0
    assert shots[3].yaw_deg == 12.0


def test_edge_file_kingside_attack_zooms_cleanly_without_void():
    # Kingside king hunt touching the h-file (f5, g6, h6, h5) must zoom cleanly at 1.34x
    tx, tz, z = fit_zoom_for_squares(["f5", "g6", "h6", "h5"], perspective="white", desired_zoom=1.34)
    assert z == 1.34
    lim_x, lim_z = max_safe_offset(z)
    assert abs(tx) <= lim_x + 1e-9
    assert abs(tz) <= lim_z + 1e-9
    assert tx > 1.0
