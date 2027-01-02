from chess_videos.v2.pipeline.script_schema import BannerSpec, BeatSpec, PostMetadata, ScriptDoc
from chess_videos.v2.pipeline.timeline import compile_timeline


def _sample_post() -> PostMetadata:
    return PostMetadata(
        tiktok_title="4-Move Checkmate Trap",
        tiktok_description="Scholar's mate trap. Save it! #chess #chesstips #chesstraps",
        youtube_title="The 4-Move Chess Trap Every Beginner Should Know #shorts",
        youtube_description="Scholar's mate.\n#chess #shorts #chesstraps",
        hashtags=["#chess", "#chesstips", "#chesstraps"],
    )


def test_compile_timeline_generates_moves_captions_sfx_and_hover_mate():
    script = ScriptDoc(
        trap_id="scholars_mate",
        theme="steel_blue",
        perspective="white",
        hook="Checkmate in four moves.",
        beats=[
            BeatSpec(say="e4, e5.", moves=["e4", "e5"]),
            BeatSpec(say="Bishop c4, knight c6.", moves=["Bc4", "Nc6"]),
            BeatSpec(say="Queen h5, knight f6.", moves=["Qh5", "Nf6"]),
            BeatSpec(
                say="Queen takes f7, and it's mate.",
                moves=["Qxf7#"],
                hover_mate=True,
                banner=BannerSpec(text="CHECKMATE", color="red", slot="board"),
                camera="mate_low",
            ),
        ],
        cta="Follow for a new trap every day.",
        keywords={"yellow": ["f7", "Queen"], "red": ["mate"], "green": []},
        post=_sample_post(),
    )
    tts_data = {
        "duration": 14.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 2.0, "text": script.hook},
            {"id": "beat_0", "t_start": 2.2, "t_end": 4.0, "text": "e4, e5."},
            {"id": "beat_1", "t_start": 4.2, "t_end": 6.5, "text": "Bishop c4, knight c6."},
            {"id": "beat_2", "t_start": 6.7, "t_end": 9.0, "text": "Queen h5, knight f6."},
            {"id": "beat_3", "t_start": 9.2, "t_end": 11.8, "text": "Queen takes f7, and it's mate."},
            {"id": "cta", "t_start": 12.2, "t_end": 13.8, "text": script.cta},
        ],
        "words": [
            {"w": "Checkmate", "s": 0.0, "e": 0.6, "seg_id": "hook"},
            {"w": "in", "s": 0.6, "e": 0.8, "seg_id": "hook"},
            {"w": "four", "s": 0.8, "e": 1.2, "seg_id": "hook"},
            {"w": "moves.", "s": 1.2, "e": 1.9, "seg_id": "hook"},
            {"w": "Queen", "s": 9.2, "e": 9.6, "seg_id": "beat_3"},
            {"w": "takes", "s": 9.6, "e": 10.0, "seg_id": "beat_3"},
            {"w": "f7,", "s": 10.0, "e": 10.5, "seg_id": "beat_3"},
            {"w": "and", "s": 10.6, "e": 10.8, "seg_id": "beat_3"},
            {"w": "it's", "s": 10.8, "e": 11.1, "seg_id": "beat_3"},
            {"w": "mate.", "s": 11.1, "e": 11.7, "seg_id": "beat_3"},
        ],
    }

    tl = compile_timeline(script, tts_data)
    assert tl.fps == 60
    assert len(tl.moves) == 7
    mate_mv = tl.moves[-1]
    assert mate_mv.is_mate is True
    assert mate_mv.hover_mate is True
    assert mate_mv.t_hover_start is not None
    assert round(mate_mv.t_end - mate_mv.t_start, 2) == 0.14
    assert any(s.kind == "mate_boom" for s in tl.sfx)
    assert tl.endcard_start >= 11.8
    assert tl.duration >= tl.endcard_start + 2.4
    # Semantic coloring check: "mate." -> red, "f7," -> yellow
    all_pill_words = [w for c in tl.captions for w in c.words]
    assert any(w["text"] == "mate." and w["color"] == "red" for w in all_pill_words)
    assert any(w["text"] == "f7," and w["color"] == "yellow" for w in all_pill_words)


def test_compile_timeline_rewind_and_knight_moves():
    script = ScriptDoc(
        trap_id="rewind_knight_demo",
        theme="olive_classic",
        perspective="white",
        hook="Watch the knight hop and rewind.",
        beats=[
            BeatSpec(say="e4, e5, knight f3, knight c6.", moves=["e4", "e5", "Nf3", "Nc6"]),
            BeatSpec(
                say="Wait, rewind that knight and play d6 instead.",
                rewind_plies=1,
                moves=["d6"],
                arrows=[("d7", "d6", "green")],
                highlight_red=["e5"],
            ),
        ],
        cta="Follow for a new trap every day.",
        post=_sample_post(),
    )
    tts_data = {
        "duration": 8.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 1.8, "text": script.hook},
            {"id": "beat_0", "t_start": 2.0, "t_end": 4.8, "text": script.beats[0].say},
            {"id": "beat_1", "t_start": 5.0, "t_end": 7.5, "text": script.beats[1].say},
        ],
        "words": [
            {"w": "Watch", "s": 0.0, "e": 0.4, "seg_id": "hook"},
            {"w": "the", "s": 0.4, "e": 0.6, "seg_id": "hook"},
            {"w": "knight.", "s": 0.6, "e": 1.2, "seg_id": "hook"},
        ],
    }

    tl = compile_timeline(script, tts_data, endcard_handle="@chesstraps")
    # 4 initial moves + 1 rewind move + 1 replacement move = 6 moves
    assert len(tl.moves) == 6
    assert tl.endcard_handle == "@chesstraps"

    # Knight moves flagged properly
    nf3 = tl.moves[2]
    nc6 = tl.moves[3]
    assert nf3.san == "Nf3"
    assert nf3.is_knight is True
    assert nf3.piece == "n"
    assert nf3.color == "white"
    assert nc6.san == "Nc6"
    assert nc6.is_knight is True
    assert nc6.color == "black"
    assert tl.moves[0].is_knight is False

    # Rewind move reverses Nc6 (c6 -> b8) and emits rewind SFX
    rewind_mv = tl.moves[4]
    assert rewind_mv.is_rewind is True
    assert rewind_mv.san == "REWIND"
    assert rewind_mv.from_sq == "c6"
    assert rewind_mv.to_sq == "b8"
    assert rewind_mv.piece == "n"
    assert rewind_mv.color == "black"
    assert any(s.kind == "rewind" for s in tl.sfx)

    # Replacement move d6 plays legally from the rewound board state
    d6_mv = tl.moves[5]
    assert d6_mv.san == "d6"
    assert d6_mv.from_sq == "d7"
    assert d6_mv.to_sq == "d6"
    assert d6_mv.t_start >= rewind_mv.t_start + 0.45
    assert len(tl.arrows) == 1
    assert len(tl.red_highlights) == 1


def _make_simple_script() -> ScriptDoc:
    return ScriptDoc(
        trap_id="simple_duration_test",
        theme="steel_blue",
        perspective="white",
        hook="Watch this opening trap.",
        beats=[
            BeatSpec(say="Play e4 to start the trap.", moves=["e4"]),
            BeatSpec(say="Black responds with e5.", moves=["e5"]),
        ],
        cta="Follow for a new trap every day.",
        post=_sample_post(),
    )


def test_moves_anchor_to_spoken_square_words_and_camera_tracks_active_move():
    script = ScriptDoc(
        trap_id="sync_test",
        theme="steel_blue",
        perspective="white",
        hook="Watch this bishop trap.",
        beats=[
            BeatSpec(say="Open e4 and black plays d5.", moves=["e4", "d5"]),
            BeatSpec(
                say="Now slide your bishop all the way to b5 with check.",
                moves=["Bb5+"],
                camera="zoom_kingside",  # intentionally wrong quadrant; move-aware camera must include f1->b5!
            ),
        ],
        cta="Follow for more.",
        post=PostMetadata(
            tiktok_title="Bishop Trap",
            tiktok_description="Quick bishop check trap. Save it! #chess #chesstips #chesstraps",
            youtube_title="Quick Bishop Check Trap for Beginners #shorts",
            youtube_description="Bishop trap.\n#chess #shorts #chesstraps",
            hashtags=["#chess", "#chesstips", "#chesstraps"],
        ),
    )
    tts_data = {
        "duration": 12.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 2.0, "text": script.hook},
            {"id": "beat_0", "t_start": 2.2, "t_end": 5.5, "text": script.beats[0].say},
            {"id": "beat_1", "t_start": 5.8, "t_end": 9.8, "text": script.beats[1].say},
            {"id": "cta", "t_start": 10.2, "t_end": 11.8, "text": script.cta},
        ],
        "words": [
            {"w": "Open", "s": 2.2, "e": 2.5, "seg_id": "beat_0"},
            {"w": "e4", "s": 2.6, "e": 3.0, "seg_id": "beat_0"},
            {"w": "and", "s": 3.1, "e": 3.3, "seg_id": "beat_0"},
            {"w": "black", "s": 3.4, "e": 3.8, "seg_id": "beat_0"},
            {"w": "plays", "s": 3.9, "e": 4.3, "seg_id": "beat_0"},
            {"w": "d5.", "s": 4.4, "e": 5.0, "seg_id": "beat_0"},
            {"w": "Now", "s": 5.8, "e": 6.1, "seg_id": "beat_1"},
            {"w": "slide", "s": 6.2, "e": 6.6, "seg_id": "beat_1"},
            {"w": "your", "s": 6.7, "e": 7.0, "seg_id": "beat_1"},
            {"w": "bishop", "s": 7.1, "e": 7.6, "seg_id": "beat_1"},
            {"w": "to", "s": 8.0, "e": 8.2, "seg_id": "beat_1"},
            {"w": "b5", "s": 8.3, "e": 8.8, "seg_id": "beat_1"},
            {"w": "check.", "s": 9.0, "e": 9.6, "seg_id": "beat_1"},
        ],
    }
    tl = compile_timeline(script, tts_data, min_duration=0.0)
    # e4 anchored near 2.6s, d5 near 4.4s, Bb5+ near 8.3s (NOT evenly spaced at 5.8s!)
    assert abs(tl.moves[0].t_start - 2.6) < 0.25
    assert abs(tl.moves[1].t_start - 4.4) < 0.25
    assert abs(tl.moves[2].t_start - 8.3) < 0.35
    # Long diagonal f1->b5 (span_x = 4, span_z = 4) centers on the diagonal with moderate portrait zoom
    bb5_cam = [c for c in tl.cameras if c.t_start <= tl.moves[2].t_start <= c.t_end][-1]
    assert 1.28 <= bb5_cam.zoom <= 1.45
    assert bb5_cam.target_x == -0.5
    assert bb5_cam.yaw_deg == 0.0


def test_compile_timeline_enforces_min_duration_over_60s():
    script = _make_simple_script()
    tts_data = {
        "duration": 58.2,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 3.0, "text": script.hook},
            {"id": "beat_0", "t_start": 3.2, "t_end": 54.0, "text": script.beats[0].say},
            {"id": "cta", "t_start": 54.5, "t_end": 58.0, "text": script.cta},
        ],
        "words": [{"w": "e4", "s": 4.0, "e": 4.4, "seg_id": "beat_0"}],
    }
    tl = compile_timeline(script, tts_data, min_duration=61.0)
    assert tl.duration >= 61.0


def test_hook_moves_play_during_hook_on_spoken_square():
    from chess_videos.v2.pipeline.verify import verify_script_moves

    script = ScriptDoc(
        trap_id="tennison_hook_test",
        theme="steel_blue",
        perspective="white",
        hook="Start with knight to f3 and trap black.",
        hook_moves=["Nf3"],
        beats=[
            BeatSpec(say="Black responds with d5.", moves=["d5"]),
            BeatSpec(say="Now push e4 to offer the pawn.", moves=["e4"]),
        ],
        cta="Follow for a new trap every day.",
        post=_sample_post(),
    )
    assert verify_script_moves(script, use_stockfish=False).ok is True

    tts_data = {
        "duration": 10.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 2.4, "text": script.hook},
            {"id": "beat_0", "t_start": 2.6, "t_end": 5.0, "text": script.beats[0].say},
            {"id": "beat_1", "t_start": 5.2, "t_end": 8.0, "text": script.beats[1].say},
            {"id": "cta", "t_start": 8.2, "t_end": 9.8, "text": script.cta},
        ],
        "words": [
            {"w": "Start", "s": 0.0, "e": 0.35, "seg_id": "hook"},
            {"w": "with", "s": 0.4, "e": 0.65, "seg_id": "hook"},
            {"w": "knight", "s": 0.7, "e": 1.05, "seg_id": "hook"},
            {"w": "to", "s": 1.1, "e": 1.25, "seg_id": "hook"},
            {"w": "f3", "s": 1.3, "e": 1.7, "seg_id": "hook"},
            {"w": "d5.", "s": 3.5, "e": 4.0, "seg_id": "beat_0"},
            {"w": "e4", "s": 6.1, "e": 6.5, "seg_id": "beat_1"},
        ],
    }
    tl = compile_timeline(script, tts_data, min_duration=0.0)
    assert len(tl.moves) == 3
    nf3 = tl.moves[0]
    assert nf3.san == "Nf3"
    assert abs(nf3.t_start - 1.3) < 0.15
    assert nf3.t_start < 2.4
    assert abs((nf3.t_start - nf3.t_cue) - 0.28) < 0.02


def test_beat_arrows_never_show_before_move_or_duplicate_move_arrow():
    script = ScriptDoc(
        trap_id="arrow_guard_test",
        theme="steel_blue",
        perspective="white",
        hook="Watch this bishop threat.",
        beats=[
            BeatSpec(say="e4 and e5.", moves=["e4", "e5"]),
            BeatSpec(
                say="Now develop your bishop to c4 attacking the weak f7 square.",
                moves=["Bc4"],
                arrows=[("f1", "c4", "yellow"), ("c4", "f7", "red")],
            ),
        ],
        cta="Follow for more.",
        post=_sample_post(),
    )
    tts_data = {
        "duration": 10.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 1.8, "text": script.hook},
            {"id": "beat_0", "t_start": 2.0, "t_end": 3.8, "text": script.beats[0].say},
            {"id": "beat_1", "t_start": 4.0, "t_end": 8.2, "text": script.beats[1].say},
            {"id": "cta", "t_start": 8.4, "t_end": 9.8, "text": script.cta},
        ],
        "words": [
            {"w": "e4", "s": 2.1, "e": 2.5, "seg_id": "beat_0"},
            {"w": "e5.", "s": 3.0, "e": 3.5, "seg_id": "beat_0"},
            {"w": "Now", "s": 4.0, "e": 4.3, "seg_id": "beat_1"},
            {"w": "bishop", "s": 5.0, "e": 5.5, "seg_id": "beat_1"},
            {"w": "to", "s": 5.7, "e": 5.9, "seg_id": "beat_1"},
            {"w": "c4", "s": 6.2, "e": 6.6, "seg_id": "beat_1"},
            {"w": "f7", "s": 7.4, "e": 7.8, "seg_id": "beat_1"},
        ],
    }
    tl = compile_timeline(script, tts_data, min_duration=0.0)
    bc4 = tl.moves[2]
    assert bc4.san == "Bc4"
    assert abs(bc4.t_start - 6.2) < 0.15
    assert abs((bc4.t_start - bc4.t_cue) - 0.28) < 0.02

    # Duplicate move arrow f1->c4 must be filtered out
    assert not any(a["from"] == "f1" and a["to"] == "c4" for a in tl.arrows)

    # Threat arrow c4->f7 must only start AFTER Bc4 lands on c4
    threat_arrows = [a for a in tl.arrows if a["from"] == "c4" and a["to"] == "f7"]
    assert len(threat_arrows) == 1
    assert threat_arrows[0]["t_start"] >= round(bc4.t_end + 0.05, 3) - 1e-6


def test_tactical_moves_zoom_in_and_schedule_move_badges():
    script = ScriptDoc(
        trap_id="zoom_badge_test",
        theme="steel_blue",
        perspective="white",
        hook="Start with knight to f3.",
        hook_moves=["Nf3"],
        beats=[
            BeatSpec(say="Black plays d5 and you offer e4.", moves=["d5", "e4"]),
            BeatSpec(say="They take on e4 and your knight hops to g5.", moves=["dxe4", "Ng5"]),
            BeatSpec(
                say="Black defends with knight f6, and d3 is brilliant.",
                moves=["Nf6", "d3"],
                move_badges={"Nf6": "??", "d3": "!!"},
                banner=BannerSpec(text="BRILLIANT", color="green", slot="top"),
            ),
        ],
        cta="Follow for more.",
        post=_sample_post(),
    )
    tts_data = {
        "duration": 16.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 2.0, "text": script.hook},
            {"id": "beat_0", "t_start": 2.2, "t_end": 5.0, "text": script.beats[0].say},
            {"id": "beat_1", "t_start": 5.2, "t_end": 9.0, "text": script.beats[1].say},
            {"id": "beat_2", "t_start": 9.2, "t_end": 13.5, "text": script.beats[2].say},
            {"id": "cta", "t_start": 13.8, "t_end": 15.5, "text": script.cta},
        ],
        "words": [
            {"w": "f3.", "s": 1.1, "e": 1.5, "seg_id": "hook"},
            {"w": "d5", "s": 2.6, "e": 3.0, "seg_id": "beat_0"},
            {"w": "e4.", "s": 4.0, "e": 4.4, "seg_id": "beat_0"},
            {"w": "e4", "s": 5.8, "e": 6.2, "seg_id": "beat_1"},
            {"w": "g5.", "s": 7.6, "e": 8.0, "seg_id": "beat_1"},
            {"w": "f6,", "s": 10.2, "e": 10.6, "seg_id": "beat_2"},
            {"w": "d3", "s": 11.8, "e": 12.2, "seg_id": "beat_2"},
        ],
    }
    tl = compile_timeline(script, tts_data, min_duration=0.0)

    # Opening move d5 (ply 1) stays wide
    d5_mv = tl.moves[1]
    d5_cam = [c for c in tl.cameras if c.t_start <= d5_mv.t_start <= c.t_end][-1]
    assert d5_cam.zoom == 1.0
    assert d5_cam.yaw_deg == 0.0

    # Quiet mid-game beat without check/badge/banner stays wide (Law 1: wide-by-default)
    ng5_mv = tl.moves[4]
    assert ng5_mv.san == "Ng5"
    ng5_cam = [c for c in tl.cameras if c.t_start <= ng5_mv.t_start <= c.t_end][-1]
    assert ng5_cam.zoom == 1.0
    assert ng5_cam.yaw_deg == 0.0

    # Vertical-span beat (Nf6 g8->f6 + d3 d2->d3 -> span_x 3.0, span_z 6.0) fits 9:16 portrait zoom with zero yaw wobble
    d3_mv = tl.moves[6]
    assert d3_mv.san == "d3"
    d3_cam = [c for c in tl.cameras if c.t_start <= d3_mv.t_start <= c.t_end][-1]
    assert 1.28 <= d3_cam.zoom <= 1.55
    assert d3_cam.yaw_deg == 0.0

    # Badges scheduled for Nf6 (??) and d3 (!!)
    assert len(tl.badges) == 2
    by_sq = {b.sq: b for b in tl.badges}
    assert by_sq["f6"].symbol == "??"
    assert by_sq["d3"].symbol == "!!"
    assert abs(by_sq["d3"].t_start - (d3_mv.t_end + 0.02)) < 0.01

    # Matching brilliant and blunder SFX scheduled
    sfx_kinds = {s.kind for s in tl.sfx}
    assert "brilliant" in sfx_kinds
    assert "blunder" in sfx_kinds


def test_sequential_hypothetical_arrows_sync_to_spoken_words():
    script = ScriptDoc(
        trap_id="damiano_sequential_arrows",
        theme="steel_blue",
        perspective="white",
        hook="Watch this Damiano trap.",
        beats=[
            BeatSpec(
                say="e4, e5, knight f3, f6, knight takes e5, pawn takes, queen h5 check.",
                moves=["e4", "e5", "Nf3", "f6", "Nxe5", "fxe5", "Qh5+"],
            ),
            BeatSpec(
                say="If black blocks with the g-pawn, queen takes e5 and wins the rook.",
                moves=[],
                arrows=[
                    ("g7", "g6", "yellow", "g"),
                    ("h5", "e5", "red", "e5"),
                    ("e5", "h8", "red", "rook"),
                ],
            ),
        ],
        cta="Follow for more.",
        post=_sample_post(),
    )
    tts_data = {
        "duration": 13.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 1.8, "text": script.hook},
            {"id": "beat_0", "t_start": 2.0, "t_end": 5.8, "text": script.beats[0].say},
            {"id": "beat_1", "t_start": 6.0, "t_end": 11.2, "text": script.beats[1].say},
            {"id": "cta", "t_start": 11.4, "t_end": 12.8, "text": script.cta},
        ],
        "words": [
            {"w": "If", "s": 6.0, "e": 6.2, "seg_id": "beat_1"},
            {"w": "black", "s": 6.2, "e": 6.5, "seg_id": "beat_1"},
            {"w": "blocks", "s": 6.5, "e": 6.8, "seg_id": "beat_1"},
            {"w": "with", "s": 6.8, "e": 7.0, "seg_id": "beat_1"},
            {"w": "the", "s": 7.0, "e": 7.2, "seg_id": "beat_1"},
            {"w": "g-pawn,", "s": 7.3, "e": 7.8, "seg_id": "beat_1"},
            {"w": "queen", "s": 7.9, "e": 8.2, "seg_id": "beat_1"},
            {"w": "takes", "s": 8.2, "e": 8.5, "seg_id": "beat_1"},
            {"w": "e5", "s": 8.6, "e": 9.0, "seg_id": "beat_1"},
            {"w": "and", "s": 9.1, "e": 9.3, "seg_id": "beat_1"},
            {"w": "wins", "s": 9.4, "e": 9.7, "seg_id": "beat_1"},
            {"w": "the", "s": 9.8, "e": 10.0, "seg_id": "beat_1"},
            {"w": "rook.", "s": 10.3, "e": 10.9, "seg_id": "beat_1"},
        ],
    }
    tl = compile_timeline(script, tts_data, min_duration=0.0)
    assert len(tl.arrows) == 3
    a_g6, a_e5, a_h8 = tl.arrows
    assert (a_g6["from"], a_g6["to"]) == ("g7", "g6")
    assert (a_e5["from"], a_e5["to"]) == ("h5", "e5")
    assert (a_h8["from"], a_h8["to"]) == ("e5", "h8")
    assert abs(a_g6["t_start"] - 7.3) < 0.01
    assert abs(a_e5["t_start"] - 8.6) < 0.01
    assert abs(a_h8["t_start"] - 10.3) < 0.01
    assert a_g6["t_start"] < a_e5["t_start"] < a_h8["t_start"]


def test_camera_zoom_includes_all_arrow_endpoints_without_clipping():
    script = ScriptDoc(
        trap_id="bishop_wide_arrows",
        theme="steel_blue",
        perspective="white",
        hook="Watch this bishop skewer.",
        beats=[
            BeatSpec(
                say="d4, d5, e4, pawn takes, bishop d3, knight f6.",
                moves=["d4", "d5", "e4", "dxe4", "Bd3", "Nf6"],
            ),
            BeatSpec(
                say="Now bishop takes e4, eyeing both g2 and the rook on a8.",
                moves=["Bxe4"],
                arrows=[("e4", "g2", "red", "g2"), ("e4", "a8", "red", "a8")],
            ),
        ],
        cta="Follow for more.",
        post=_sample_post(),
    )
    tts_data = {
        "duration": 11.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 1.6, "text": script.hook},
            {"id": "beat_0", "t_start": 1.8, "t_end": 5.2, "text": script.beats[0].say},
            {"id": "beat_1", "t_start": 5.5, "t_end": 9.4, "text": script.beats[1].say},
            {"id": "cta", "t_start": 9.6, "t_end": 10.8, "text": script.cta},
        ],
        "words": [
            {"w": "Now", "s": 5.5, "e": 5.8, "seg_id": "beat_1"},
            {"w": "bishop", "s": 5.8, "e": 6.2, "seg_id": "beat_1"},
            {"w": "e4,", "s": 6.5, "e": 6.9, "seg_id": "beat_1"},
            {"w": "g2", "s": 7.6, "e": 8.0, "seg_id": "beat_1"},
            {"w": "a8.", "s": 8.6, "e": 9.1, "seg_id": "beat_1"},
        ],
    }
    tl = compile_timeline(script, tts_data, min_duration=0.0)
    bxe4 = tl.moves[-1]
    assert bxe4.san == "Bxe4"
    beat1_cams = [c for c in tl.cameras if c.t_start <= bxe4.t_start <= c.t_end]
    assert len(beat1_cams) == 1
    cam = beat1_cams[0]
    assert cam.preset == "wide"
    assert cam.zoom == 1.0
    assert cam.target_x == 0.0
    assert cam.target_z == 0.0
    assert cam.yaw_deg == 0.0


def test_captions_never_leak_next_sentence_or_segment_across_pause():
    from chess_videos.v2.pipeline.timeline import _group_captions

    words = [
        # Sentence 1 with question mark: "Can you see it?" -> ["Can", "you", "see"], ["it?"]
        {"w": "Can", "s": 0.00, "e": 0.20, "seg_id": "beat_0"},
        {"w": "you", "s": 0.21, "e": 0.40, "seg_id": "beat_0"},
        {"w": "see", "s": 0.41, "e": 0.65, "seg_id": "beat_0"},
        {"w": "it?", "s": 0.66, "e": 0.90, "seg_id": "beat_0"},
        {"w": "Queen", "s": 0.92, "e": 1.20, "seg_id": "beat_0"},
        {"w": "to", "s": 1.21, "e": 1.35, "seg_id": "beat_0"},
        {"w": "f7.", "s": 1.36, "e": 1.70, "seg_id": "beat_0"},
        # Missing punctuation, same seg_id, pause >= 0.22s before "Queen"
        {"w": "see", "s": 2.00, "e": 2.25, "seg_id": "beat_1"},
        {"w": "it", "s": 2.26, "e": 2.50, "seg_id": "beat_1"},
        {"w": "Queen", "s": 2.75, "e": 3.05, "seg_id": "beat_1"},
        # Missing punctuation, tiny gap (0.05s), but seg_id changes before "checkmate"
        {"w": "takes", "s": 3.10, "e": 3.40, "seg_id": "beat_1"},
        {"w": "checkmate", "s": 3.45, "e": 3.90, "seg_id": "beat_2"},
    ]
    captions = _group_captions(words, keywords={"yellow": ["Queen", "f7"], "red": ["checkmate"]})
    pill_texts = [[w["text"] for w in c.words] for c in captions]

    assert pill_texts == [
        ["Can", "you", "see"],
        ["it?"],
        ["Queen", "to", "f7."],
        ["see", "it"],
        ["Queen", "takes"],
        ["checkmate"],
    ]
    # No caption pill may bleed past the start of the following pill
    for prev_c, next_c in zip(captions, captions[1:]):
        assert prev_c.t_end <= next_c.t_start


def test_portrait_camera_zooms_right_side_kingside_attack_and_center_sacrifice():
    from chess_videos.v2.pipeline.camera_director import fit_zoom_for_squares, max_safe_offset

    # Center knight sacrifice Nxe5 (f3 -> e5): keeps full 1.44x sacrifice focus
    tx_n, tz_n, zoom_n = fit_zoom_for_squares(
        squares=["f3", "e5"],
        perspective="white",
        desired_zoom=1.44,
    )
    assert zoom_n == 1.44
    assert abs(tx_n) <= max_safe_offset(zoom_n)[0] + 1e-9

    # Right-side kingside cluster (g7, g6, f6, e5): zooms 1.34x shifted right & edge-clamped
    tx_q, tz_q, zoom_q = fit_zoom_for_squares(
        squares=["g7", "g6", "f6", "e5"],
        perspective="white",
        desired_zoom=1.34,
    )
    assert zoom_q == 1.34
    assert tx_q > 1.0
    assert tx_q <= max_safe_offset(zoom_q)[0] + 1e-9

    # Full-width threat (a8 + g2): stays 1.0x wide
    tx_w, tz_w, zoom_w = fit_zoom_for_squares(
        squares=["e4", "a8", "g2"],
        perspective="white",
        desired_zoom=1.44,
    )
    assert (tx_w, tz_w, zoom_w) == (0.0, 0.0, 1.0)


def test_checkmate_banner_holds_at_least_1_85_seconds_before_endcard():
    script = ScriptDoc(
        trap_id="checkmate_hold_test",
        theme="steel_blue",
        perspective="white",
        hook="Checkmate in four moves.",
        beats=[
            BeatSpec(say="e4, e5, bishop c4, knight c6, queen h5, knight f6.", moves=["e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6"]),
            BeatSpec(
                say="Queen takes f7, checkmate!",
                moves=["Qxf7#"],
                hover_mate=True,
                banner=BannerSpec(text="CHECKMATE", color="red", slot="board"),
                camera="mate_low",
            ),
        ],
        cta="Follow for a new trap every day.",
        post=_sample_post(),
    )
    # Deliberately place CTA only 0.4s after beat_1 ends so timeline must extend the hold
    tts_data = {
        "duration": 14.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 2.0, "text": script.hook},
            {"id": "beat_0", "t_start": 2.2, "t_end": 8.0, "text": script.beats[0].say},
            {"id": "beat_1", "t_start": 8.2, "t_end": 11.0, "text": script.beats[1].say},
            {"id": "cta", "t_start": 11.4, "t_end": 13.6, "text": script.cta},
        ],
        "words": [
            {"w": "Queen", "s": 8.2, "e": 8.6, "seg_id": "beat_1"},
            {"w": "takes", "s": 8.7, "e": 9.1, "seg_id": "beat_1"},
            {"w": "f7,", "s": 9.2, "e": 9.7, "seg_id": "beat_1"},
            {"w": "checkmate!", "s": 9.8, "e": 10.9, "seg_id": "beat_1"},
        ],
    }

    tl = compile_timeline(script, tts_data, min_duration=0.0)
    mate_mv = tl.moves[-1]
    assert mate_mv.hover_mate is True
    assert tl.endcard_start >= round(mate_mv.t_end + 1.85, 3)

    mate_banners = [b for b in tl.banners if "CHECKMATE" in b.text.upper()]
    assert len(mate_banners) == 1
    assert mate_banners[0].t_end == round(tl.endcard_start + 0.05, 3)
    assert mate_banners[0].t_end - mate_mv.t_end >= 1.85
    assert tl.duration >= round(tl.endcard_start + 2.8, 3)


def test_discovered_check_points_from_bishop_not_pawn_and_double_check_points_from_both():
    script = ScriptDoc(
        trap_id="damiano_check_geometry",
        theme="steel_blue",
        perspective="white",
        hook="Watch this Damiano king hunt.",
        beats=[
            BeatSpec(
                say="e4, e5, Nf3, f6, Nxe5, fxe5, Qh5+, Ke7, Qxe5+, Kf7, Bc4+, Kg6, Qf5+, Kh6.",
                moves=[
                    "e4", "e5", "Nf3", "f6", "Nxe5", "fxe5",
                    "Qh5+", "Ke7", "Qxe5+", "Kf7", "Bc4+", "Kg6", "Qf5+", "Kh6",
                ],
            ),
            BeatSpec(
                say="Push d4 discovered check from the c1 bishop, black blocks g5.",
                moves=["d4+", "g5"],
            ),
            BeatSpec(
                say="Push h4, black plays Be7, and hxg5 is double check.",
                moves=["h4", "Be7", "hxg5+"],
            ),
        ],
        cta="Follow for more.",
        post=_sample_post(),
    )
    tts_data = {
        "duration": 18.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 1.8, "text": script.hook},
            {"id": "beat_0", "t_start": 2.0, "t_end": 9.0, "text": script.beats[0].say},
            {"id": "beat_1", "t_start": 9.2, "t_end": 12.8, "text": script.beats[1].say},
            {"id": "beat_2", "t_start": 13.0, "t_end": 16.5, "text": script.beats[2].say},
            {"id": "cta", "t_start": 16.7, "t_end": 17.8, "text": script.cta},
        ],
        "words": [],
    }
    tl = compile_timeline(script, tts_data, min_duration=0.0)
    by_san = {m.san: m for m in tl.moves}

    d4_mv = by_san["d4+"]
    assert d4_mv.is_check is True
    assert d4_mv.check_king_sq == "h6"
    assert d4_mv.check_attacker_sqs == ["c1"]

    hxg5_mv = by_san["hxg5+"]
    assert hxg5_mv.is_check is True
    assert hxg5_mv.check_king_sq == "h6"
    assert hxg5_mv.check_attacker_sqs == ["g5", "h1"]


def test_king_square_in_beat_highlight_red_is_stripped_so_king_never_glows_before_check():
    script = ScriptDoc(
        trap_id="damiano_king_highlight_strip",
        theme="steel_blue",
        perspective="white",
        hook="Watch this bishop check.",
        beats=[
            BeatSpec(
                say="e4, e5, Nf3, f6, Nxe5, fxe5, Qh5+, Ke7, Qxe5+, Kf7.",
                moves=["e4", "e5", "Nf3", "f6", "Nxe5", "fxe5", "Qh5+", "Ke7", "Qxe5+", "Kf7"],
            ),
            BeatSpec(
                say="Now bishop c4 delivers check to the king on f7.",
                moves=["Bc4+"],
                highlight_red=["f7"],
                arrows=[("c4", "f7", "red")],
            ),
        ],
        cta="Follow for more.",
        post=_sample_post(),
    )
    tts_data = {
        "duration": 14.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 1.8, "text": script.hook},
            {"id": "beat_0", "t_start": 2.0, "t_end": 8.0, "text": script.beats[0].say},
            {"id": "beat_1", "t_start": 8.2, "t_end": 12.2, "text": script.beats[1].say},
            {"id": "cta", "t_start": 12.4, "t_end": 13.8, "text": script.cta},
        ],
        "words": [
            {"w": "c4", "s": 9.5, "e": 9.9, "seg_id": "beat_1"},
            {"w": "f7.", "s": 11.2, "e": 11.7, "seg_id": "beat_1"},
        ],
    }
    tl = compile_timeline(script, tts_data, min_duration=0.0)
    assert not any(h["sq"].lower() == "f7" for h in tl.red_highlights)
    assert not any(a["from"] == "c4" and a["to"] == "f7" and a["color"] == "red" for a in tl.arrows)

    bc4_mv = tl.moves[-1]
    assert bc4_mv.san == "Bc4+"
    assert bc4_mv.is_check is True
    assert bc4_mv.check_king_sq == "f7"
    assert bc4_mv.check_attacker_sqs == ["c4"]


def test_question_caption_holds_during_thinking_pause_and_respects_width_guard():
    from chess_videos.v2.pipeline.timeline import _group_captions

    words = [
        {"w": "Can", "s": 1.0, "e": 1.15, "seg_id": "beat_0"},
        {"w": "you", "s": 1.16, "e": 1.28, "seg_id": "beat_0"},
        {"w": "see", "s": 1.30, "e": 1.45, "seg_id": "beat_0"},
        {"w": "it?", "s": 1.46, "e": 1.65, "seg_id": "beat_0"},
        # 1.5s thinking pause
        {"w": "completely", "s": 3.20, "e": 3.60, "seg_id": "beat_0"},
        {"w": "undefended", "s": 3.62, "e": 4.05, "seg_id": "beat_0"},
        {"w": "pawn.", "s": 4.07, "e": 4.35, "seg_id": "beat_0"},
    ]
    caps = _group_captions(words, {"yellow": [], "red": [], "green": []})
    q_cap = next(c for c in caps if any(w["text"] == "it?" for w in c.words))
    # Held ~1.15s past 1.65 -> 2.80s instead of disappearing at 1.73s
    assert q_cap.t_end >= 2.6
    # Anti-orphan 2+2 split: "Can you" / "see it?" instead of stranding lone "it?"
    assert [w["text"] for w in q_cap.words] == ["see", "it?"]

    # Long words must not exceed 20 chars combined in a single multi-word caption pill group
    for c in caps:
        if len(c.words) >= 2:
            combined = " ".join(w["text"] for w in c.words)
            assert len(combined) <= 20


def test_hover_mate_with_question_pause_stays_wide_until_reveal_move():
    script = ScriptDoc(
        trap_id="hover_q_test",
        theme="steel_blue",
        perspective="white",
        hook="Watch this mate.",
        beats=[
            BeatSpec(say="e4, e5, bishop c4, knight c6, queen h5, knight f6.", moves=["e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6"]),
            BeatSpec(
                say="Mate in one. Can you see it? Queen takes f7, and checkmate.",
                moves=["Qxf7#"],
                hover_mate=True,
                camera="mate_low",
            ),
        ],
        cta="Follow for more.",
        post=_sample_post(),
    )
    tts_data = {
        "duration": 18.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 1.8, "text": script.hook},
            {"id": "beat_0", "t_start": 2.0, "t_end": 8.0, "text": script.beats[0].say},
            {
                "id": "beat_1",
                "t_start": 8.2,
                "t_end": 14.2,
                "text": script.beats[1].say,
                "question_pauses": [{"t_start": 10.2, "t_end": 11.7}],
            },
            {"id": "cta", "t_start": 16.1, "t_end": 17.8, "text": script.cta},
        ],
        "words": [
            {"w": "Can", "s": 9.4, "e": 9.6, "seg_id": "beat_1"},
            {"w": "you", "s": 9.6, "e": 9.8, "seg_id": "beat_1"},
            {"w": "see", "s": 9.8, "e": 10.0, "seg_id": "beat_1"},
            {"w": "it?", "s": 10.0, "e": 10.2, "seg_id": "beat_1"},
            {"w": "Queen", "s": 11.7, "e": 12.1, "seg_id": "beat_1"},
            {"w": "takes", "s": 12.1, "e": 12.4, "seg_id": "beat_1"},
            {"w": "f7,", "s": 12.4, "e": 12.9, "seg_id": "beat_1"},
            {"w": "checkmate.", "s": 13.4, "e": 14.1, "seg_id": "beat_1"},
        ],
    }
    tl = compile_timeline(script, tts_data, min_duration=0.0)
    mate_mv = tl.moves[-1]
    assert mate_mv.hover_mate is True
    # Piece does NOT lift during the 10.2..11.7 thinking pause (so answer is not spoiled!)
    assert mate_mv.t_hover_start >= 11.7
    # Anti-spoiler: pre-cue arrow/highlight MUST NOT fire inside the thinking pause (< 11.7)
    assert mate_mv.t_cue >= 11.7
    # Anti-spoiler: camera stays WIDE during the question + thinking pause (10.2..11.7)
    # and ONLY pushes into hover_mate when the answer move begins (>= 11.7)
    hover_cam = next(c for c in tl.cameras if c.preset == "hover_mate")
    assert hover_cam.t_start >= 11.7
    cam_during_question = [c for c in tl.cameras if c.t_start <= 10.5 <= c.t_end][-1]
    assert cam_during_question.preset == "wide"
    assert cam_during_question.zoom == 1.0
    # mate_low weights 65% toward mated king: f7 (1.5, -2.5) and e8 (0.5, -3.5) -> (0.85, -2.6 clamped)
    mate_cam = next(c for c in tl.cameras if c.preset == "mate_low")
    assert mate_cam.target_x == 0.85
    assert mate_cam.target_z == -2.6


def test_hover_mate_with_post_mate_explanation_slams_on_checkmate_word_not_beat_end():
    script = ScriptDoc(
        trap_id="hover_post_explain_test",
        theme="steel_blue",
        perspective="white",
        hook="Watch this mate.",
        beats=[
            BeatSpec(say="e4, e5, bishop c4, knight c6, queen h5, knight f6.", moves=["e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6"]),
            BeatSpec(
                say="Mate in one. Can you see it? Queen takes f7, and it's checkmate. Your bishop guards the queen, so his king can't take.",
                moves=["Qxf7#"],
                hover_mate=True,
                banner=BannerSpec(text="CHECKMATE", color="red", slot="board"),
                camera="mate_low",
            ),
        ],
        cta="Follow for more.",
        post=_sample_post(),
    )
    tts_data = {
        "duration": 22.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 1.8, "text": script.hook},
            {"id": "beat_0", "t_start": 2.0, "t_end": 8.0, "text": script.beats[0].say},
            {
                "id": "beat_1",
                "t_start": 8.2,
                "t_end": 18.2,
                "text": script.beats[1].say,
                "question_pauses": [{"t_start": 10.2, "t_end": 11.7}],
            },
            {"id": "cta", "t_start": 20.1, "t_end": 21.8, "text": script.cta},
        ],
        "words": [
            {"w": "Can", "s": 9.4, "e": 9.6, "seg_id": "beat_1"},
            {"w": "you", "s": 9.6, "e": 9.8, "seg_id": "beat_1"},
            {"w": "see", "s": 9.8, "e": 10.0, "seg_id": "beat_1"},
            {"w": "it?", "s": 10.0, "e": 10.2, "seg_id": "beat_1"},
            {"w": "Queen", "s": 11.7, "e": 12.1, "seg_id": "beat_1"},
            {"w": "takes", "s": 12.1, "e": 12.4, "seg_id": "beat_1"},
            {"w": "f7,", "s": 12.4, "e": 12.8, "seg_id": "beat_1"},
            {"w": "and", "s": 12.8, "e": 13.0, "seg_id": "beat_1"},
            {"w": "it's", "s": 13.0, "e": 13.2, "seg_id": "beat_1"},
            {"w": "checkmate.", "s": 13.3, "e": 13.9, "seg_id": "beat_1"},
            {"w": "Your", "s": 14.2, "e": 14.5, "seg_id": "beat_1"},
            {"w": "bishop", "s": 14.5, "e": 14.9, "seg_id": "beat_1"},
            {"w": "guards", "s": 14.9, "e": 15.3, "seg_id": "beat_1"},
            {"w": "the", "s": 15.3, "e": 15.5, "seg_id": "beat_1"},
            {"w": "queen,", "s": 15.5, "e": 15.9, "seg_id": "beat_1"},
            {"w": "so", "s": 16.0, "e": 16.2, "seg_id": "beat_1"},
            {"w": "his", "s": 16.2, "e": 16.5, "seg_id": "beat_1"},
            {"w": "king", "s": 16.5, "e": 16.9, "seg_id": "beat_1"},
            {"w": "can't", "s": 16.9, "e": 17.4, "seg_id": "beat_1"},
            {"w": "take.", "s": 17.4, "e": 18.1, "seg_id": "beat_1"},
        ],
    }
    tl = compile_timeline(script, tts_data, min_duration=0.0)
    mate_mv = tl.moves[-1]
    # Hover starts right when "Queen" is spoken (11.7s), NOT delayed to t1 - 1.45 (16.75s)!
    assert mate_mv.t_hover_start == 11.7
    assert mate_mv.t_cue == 11.7
    # Slam locks onto "checkmate." (~13.25s), NOT delayed to t1 - 0.22 (17.98s)!
    assert abs(mate_mv.t_start - 13.25) < 0.1
    assert mate_mv.t_end < 14.0
    # CHECKMATE banner and mate_low camera are already live during the post-mate explanation
    mate_banner = next(b for b in tl.banners if b.text == "CHECKMATE")
    assert mate_banner.t_start == mate_mv.t_end
    mate_cam = next(c for c in tl.cameras if c.preset == "mate_low")
    assert mate_cam.t_start == mate_mv.t_start
    assert mate_cam.t_end >= 18.2 + 3.4


def test_event_locked_red_highlights_and_tactical_banners_wait_for_move_impact():
    script = ScriptDoc(
        trap_id="event_locked_test",
        theme="steel_blue",
        perspective="white",
        hook="Watch this trap.",
        beats=[
            BeatSpec(say="e4 and e5.", moves=["e4", "e5"]),
            BeatSpec(
                say="Knight f3, and if he plays f6, that is a blunder.",
                moves=["Nf3", "f6"],
                highlight_red=["f6"],
                move_badges={"f6": "??"},
                banner=BannerSpec(text="THE BLUNDER ??", color="red", slot="board"),
            ),
        ],
        cta="Follow for more.",
        post=_sample_post(),
    )
    tts_data = {
        "duration": 12.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 1.6, "text": script.hook},
            {"id": "beat_0", "t_start": 1.8, "t_end": 3.6, "text": script.beats[0].say},
            {"id": "beat_1", "t_start": 3.8, "t_end": 9.8, "text": script.beats[1].say},
            {"id": "cta", "t_start": 10.0, "t_end": 11.8, "text": script.cta},
        ],
        "words": [
            {"w": "f3,", "s": 4.2, "e": 4.6, "seg_id": "beat_1"},
            {"w": "f6,", "s": 6.8, "e": 7.2, "seg_id": "beat_1"},
        ],
    }
    tl = compile_timeline(script, tts_data, min_duration=0.0)
    f6_mv = next(m for m in tl.moves if m.san == "f6")
    # Red highlight on f6 must NOT appear at beat start (3.8s); it waits for f6 to land!
    f6_rh = next(h for h in tl.red_highlights if h["sq"] == "f6")
    assert f6_rh["t_start"] == f6_mv.t_end
    assert f6_rh["t_start"] > 6.8
    # Tactical banner waits for the badged blunder move f6 to land (not t0 + 0.08 = 3.88s!)
    blunder_banner = next(b for b in tl.banners if b.text == "THE BLUNDER ??")
    assert blunder_banner.t_start == f6_mv.t_end


def test_short_engagement_question_caption_holds_across_070s_pause():
    from chess_videos.v2.pipeline.timeline import _group_captions

    words = [
        {"w": "is", "s": 1.0, "e": 1.15, "seg_id": "beat_1"},
        {"w": "called?", "s": 1.16, "e": 1.45, "seg_id": "beat_1"},
        # 0.70s snappy engagement pause
        {"w": "Comment", "s": 2.15, "e": 2.45, "seg_id": "beat_1"},
        {"w": "below.", "s": 2.46, "e": 2.80, "seg_id": "beat_1"},
    ]
    caps = _group_captions(words, {"yellow": [], "red": [], "green": []})
    q_cap = next(c for c in caps if any(w["text"] == "called?" for w in c.words))
    # Held cleanly through most of the 0.70s pause (up to 2.07s) instead of vanishing at 1.53s
    assert q_cap.t_end >= 2.0
    assert q_cap.t_end < 2.15


def test_rewind_to_ply_emits_reset_move_and_wide_camera_for_multi_move_sideline():
    script = ScriptDoc(
        trap_id="rewind_to_ply_demo",
        theme="steel_blue",
        perspective="black",
        hook="Punish the Italian Game on move three.",
        hook_moves=["e4", "e5", "Nf3", "Nc6", "Bc4"],
        beats=[
            BeatSpec(say="Push f5 right away.", moves=["f5"]),
            BeatSpec(say="After knight c3, take e4, knight takes, fork with d5.", moves=["Nc3", "fxe4", "Nxe4", "d5"]),
            BeatSpec(
                say="Let's reset to move three. If White ignores the bait with d3, play knight f6, White castles, and bishop c5.",
                rewind_to_ply=6,
                moves=["d3", "Nf6", "O-O", "Bc5"],
            ),
        ],
        cta="Follow for more.",
        post=_sample_post(),
    )
    tts_data = {
        "duration": 16.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 2.0, "text": script.hook},
            {"id": "beat_0", "t_start": 2.2, "t_end": 4.2, "text": script.beats[0].say},
            {"id": "beat_1", "t_start": 4.4, "t_end": 8.4, "text": script.beats[1].say},
            {"id": "beat_2", "t_start": 8.6, "t_end": 14.0, "text": script.beats[2].say},
            {"id": "cta", "t_start": 14.2, "t_end": 15.8, "text": script.cta},
        ],
        "words": [
            {"w": "d3,", "s": 10.2, "e": 10.6, "seg_id": "beat_2"},
            {"w": "f6", "s": 11.4, "e": 11.8, "seg_id": "beat_2"},
            {"w": "c5.", "s": 12.8, "e": 13.3, "seg_id": "beat_2"},
        ],
    }
    tl = compile_timeline(script, tts_data, min_duration=0.0)
    reset_mvs = [m for m in tl.moves if m.is_rewind and m.san == "RESET"]
    assert len(reset_mvs) == 1
    rm = reset_mvs[0]
    assert rm.t_start == 8.6
    assert round(rm.t_end - rm.t_start, 2) == 0.42
    assert any(s.kind == "rewind" and s.t == 8.6 for s in tl.sfx)

    # Sideline moves d3, Nf6, O-O, Bc5 play cleanly after RESET
    post_reset = [m for m in tl.moves if m.t_start > rm.t_end]
    assert [m.san for m in post_reset] == ["d3", "Nf6", "O-O", "Bc5"]
    # First post-reset move must NOT fire pre-cue highlight/arrow during the RESET cross-fade
    assert post_reset[0].t_cue >= rm.t_end
    # Camera during the rewind sideline beat stays wide (1.0x)
    side_cam = [c for c in tl.cameras if c.t_start <= 10.2 <= c.t_end][-1]
    assert side_cam.preset == "wide"
    assert side_cam.zoom == 1.0


def test_reset_never_overlaps_prev_move_and_blunder_banner_locks_to_blunder_badge():
    script = ScriptDoc(
        trap_id="reset_and_blunder_lock",
        theme="olive_classic",
        perspective="white",
        hook="Play g4.",
        hook_moves=["g4"],
        beats=[
            BeatSpec(say="d5, bishop g2, bishop takes g4.", moves=["d5", "Bg2", "Bxg4"]),
            BeatSpec(
                say="Offer c4, and he takes on c4. Huge blunder.",
                moves=["c4", "dxc4"],
                move_badges={"c4": "!!", "dxc4": "??"},
                banner=BannerSpec(text="THE BLUNDER ??", color="red", slot="board"),
            ),
            BeatSpec(
                say="Reset to move two. Play c6, h3, e5.",
                rewind_to_ply=3,
                moves=["c6", "h3", "e5"],
                highlight_red=["g4"],
            ),
        ],
        cta="Follow for more.",
        post=_sample_post(),
    )
    # Place beat_1's dxc4 word very late (9.9s -> t_end=10.18s) while beat_2 starts at 10.0s
    tts_data = {
        "duration": 16.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 1.2, "text": script.hook},
            {"id": "beat_0", "t_start": 1.4, "t_end": 5.0, "text": script.beats[0].say},
            {"id": "beat_1", "t_start": 5.2, "t_end": 10.0, "text": script.beats[1].say},
            {"id": "beat_2", "t_start": 10.0, "t_end": 14.5, "text": script.beats[2].say},
            {"id": "cta", "t_start": 14.7, "t_end": 15.8, "text": script.cta},
        ],
        "words": [
            {"w": "c4,", "s": 6.0, "e": 6.3, "seg_id": "beat_1"},
            {"w": "takes", "s": 9.9, "e": 10.0, "seg_id": "beat_1"},
            {"w": "c6,", "s": 10.2, "e": 10.5, "seg_id": "beat_2"},
        ],
    }
    tl = compile_timeline(script, tts_data, min_duration=0.0)
    dxc4_mv = next(m for m in tl.moves if m.san == "dxc4")
    c4_mv = next(m for m in tl.moves if m.san == "c4")
    reset_mv = next(m for m in tl.moves if m.is_rewind and m.san == "RESET")
    c6_mv = next(m for m in tl.moves if m.san == "c6")

    # THE BLUNDER ?? locks to dxc4 (??), NOT c4 (!!)
    blunder_banner = next(b for b in tl.banners if b.text == "THE BLUNDER ??")
    assert blunder_banner.t_start == dxc4_mv.t_end
    assert blunder_banner.t_start > c4_mv.t_end

    # RESET waits until dxc4 finishes (never cuts off previous move mid-slide)
    assert reset_mv.t_start >= dxc4_mv.t_end
    # First post-reset move pre-cue waits until RESET finishes
    assert c6_mv.t_cue >= reset_mv.t_end
    # Non-landing red highlight on RESET beat waits until RESET finishes
    g4_rh = next(h for h in tl.red_highlights if h["sq"] == "g4")
    assert g4_rh["t_start"] >= reset_mv.t_end


def test_double_rewind_checkmate_transitions_cleanly_to_hover_mate_and_mate_low():
    script = ScriptDoc(
        trap_id="wayward_double_rewind_mate",
        theme="steel_blue",
        perspective="black",
        style="humor",
        hook="Punish the Wayward Queen.",
        hook_moves=["e4", "e5", "Qh5", "Nc6"],
        beats=[
            BeatSpec(say="Bishop c4, g6, queen f3, knight f6.", moves=["Bc4", "g6", "Qf3", "Nf6"]),
            BeatSpec(
                say="First, what if White plays calmly with knight e2? Bishop g7, castles, castles.",
                moves=["Ne2", "Bg7", "O-O", "O-O"],
            ),
            BeatSpec(
                say="Now reset to move four. If he pushes g4, knight d4, queen d1, d5, pawn takes, bishop takes g4, f3, knight e4, pawn takes, queen h4 check, king f1.",
                rewind_to_ply=8,
                moves=["g4", "Nd4", "Qd1", "d5", "exd5", "Bxg4", "f3", "Ne4", "fxg4", "Qh4+", "Kf1"],
            ),
            BeatSpec(
                say="Mate in one. Can you see it? Queen to f2, and it's checkmate.",
                moves=["Qf2#"],
                hover_mate=True,
                camera="mate_low",
                banner=BannerSpec(text="CHECKMATE", color="red", slot="board"),
            ),
        ],
        cta="Follow for more.",
        post=_sample_post(),
    )
    tts_data = {
        "duration": 26.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 2.0, "text": script.hook},
            {"id": "beat_0", "t_start": 2.2, "t_end": 5.5, "text": script.beats[0].say},
            {"id": "beat_1", "t_start": 5.7, "t_end": 9.5, "text": script.beats[1].say},
            {"id": "beat_2", "t_start": 9.7, "t_end": 18.0, "text": script.beats[2].say},
            {
                "id": "beat_3",
                "t_start": 18.2,
                "t_end": 23.5,
                "text": script.beats[3].say,
                "question_pauses": [{"t_start": 20.0, "t_end": 21.5}],
            },
            {"id": "cta", "t_start": 24.0, "t_end": 25.5, "text": script.cta},
        ],
        "words": [
            {"w": "it?", "s": 19.7, "e": 20.0, "seg_id": "beat_3"},
            {"w": "Queen", "s": 21.5, "e": 21.9, "seg_id": "beat_3"},
            {"w": "f2,", "s": 22.0, "e": 22.4, "seg_id": "beat_3"},
            {"w": "checkmate.", "s": 22.6, "e": 23.3, "seg_id": "beat_3"},
        ],
    }
    tl = compile_timeline(script, tts_data, min_duration=0.0)
    reset_mvs = [m for m in tl.moves if m.is_rewind and m.san == "RESET"]
    assert len(reset_mvs) == 1
    mate_mv = tl.moves[-1]
    assert mate_mv.san == "Qf2#"
    assert mate_mv.is_mate is True
    assert mate_mv.hover_mate is True
    assert mate_mv.t_hover_start >= 21.5
    assert any(c.preset == "hover_mate" for c in tl.cameras)
    assert any(c.preset == "mate_low" for c in tl.cameras)


def test_danish_gambit_parallel_2ply_rewind_clears_prior_overlays_restores_check_and_delays_banner():
    script = ScriptDoc(
        trap_id="danish_rewind_ref_test",
        theme="steel_blue",
        perspective="white",
        hook="e4, e5, then knight to f3.",
        hook_moves=["e4", "e5", "Nf3"],
        beats=[
            BeatSpec(
                say="Next game, try the Danish Gambit with d4, takes, c3, takes, bishop c4, takes, bishop takes b2.",
                rewind_plies=1,
                moves=["d4", "exd4", "c3", "dxc3", "Bc4", "cxb2", "Bxb2"],
            ),
            BeatSpec(
                say="Say they push d5, bishop takes, c6 is the blunder.",
                moves=["d5", "Bxd5", "c6"],
                move_badges={"c6": "??"},
            ),
            BeatSpec(
                say="Sacrifice bishop f7 check, king takes, and you win the queen on d8 for nothing.",
                moves=["Bxf7+", "Kxf7", "Qxd8"],
                move_badges={"Bxf7+": "!!"},
                banner=BannerSpec(text="QUEEN FOR FREE", color="green", slot="board"),
            ),
            BeatSpec(
                say="Rewind one move. Suppose the king walks up to e7, then bishop a3 gives check.",
                rewind_plies=2,
                moves=["Ke7", "Ba3+"],
                banner=BannerSpec(text="WHAT IF KING E7 ?", color="yellow", slot="board"),
            ),
        ],
        cta="Follow for more.",
        post=_sample_post(),
    )
    tts_data = {
        "duration": 24.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 2.0, "text": script.hook},
            {"id": "beat_0", "t_start": 2.2, "t_end": 9.0, "text": script.beats[0].say},
            {"id": "beat_1", "t_start": 9.2, "t_end": 13.0, "text": script.beats[1].say},
            {"id": "beat_2", "t_start": 13.2, "t_end": 17.5, "text": script.beats[2].say},
            {"id": "beat_3", "t_start": 17.7, "t_end": 22.5, "text": script.beats[3].say},
            {"id": "cta", "t_start": 22.7, "t_end": 23.8, "text": script.cta},
        ],
        "words": [
            {"w": "Rewind", "s": 17.7, "e": 18.0, "seg_id": "beat_3"},
            {"w": "one", "s": 18.0, "e": 18.2, "seg_id": "beat_3"},
            {"w": "move.", "s": 18.2, "e": 18.5, "seg_id": "beat_3"},
            {"w": "Suppose", "s": 19.15, "e": 19.45, "seg_id": "beat_3"},
            {"w": "e7,", "s": 19.9, "e": 20.3, "seg_id": "beat_3"},
            {"w": "a3", "s": 21.4, "e": 21.8, "seg_id": "beat_3"},
        ],
    }
    tl = compile_timeline(script, tts_data, min_duration=0.0)

    # Hook habit rewind: Nf3 -> g1 flagged as is_knight=True
    hook_rw = next(m for m in tl.moves if m.is_rewind and m.from_sq == "f3")
    assert hook_rw.to_sq == "g1"
    assert hook_rw.is_knight is True

    # 2-ply tactical rewind: Qxd8 (d8->d1) and Kxf7 (f7->e8) run in tight parallel (0.08s stagger)
    tactical_rws = [m for m in tl.moves if m.is_rewind and m.t_start >= 17.0]
    assert len(tactical_rws) == 2
    assert tactical_rws[0].from_sq == "d8" and tactical_rws[0].to_sq == "d1"
    assert tactical_rws[1].from_sq == "f7" and tactical_rws[1].to_sq == "e8"
    assert abs((tactical_rws[1].t_start - tactical_rws[0].t_start) - 0.08) < 1e-6

    # Restored position after rewinding Qxd8 + Kxf7 IS Bxf7+ check on e8!
    assert tactical_rws[1].is_check is True
    assert tactical_rws[1].check_king_sq == "e8"
    assert tactical_rws[1].check_attacker_sqs == ["f7"]

    # Clean slate: prior QUEEN FOR FREE banner and !! badge clamped BEFORE rewind starts
    q_banner = next(b for b in tl.banners if b.text == "QUEEN FOR FREE")
    assert q_banner.t_end <= tactical_rws[0].t_start - 0.05
    for bd in tl.badges:
        if bd.t_start < tactical_rws[0].t_start:
            assert bd.t_end <= tactical_rws[0].t_start - 0.05

    # Sideline banner WHAT IF KING E7 ? does NOT fire during rewind motion
    what_if_banner = next(b for b in tl.banners if b.text == "WHAT IF KING E7 ?")
    assert what_if_banner.t_start >= tactical_rws[1].t_end + 0.10

    # Caption "Rewind one move." holds cleanly across the 0.65s settle pause
    rw_cap = next(c for c in tl.captions if any(w["text"] == "move." for w in c.words))
    assert rw_cap.t_end >= 19.0
    assert rw_cap.t_end < 19.15


def test_narration_synced_reset_anchors_to_spoken_reset_word_and_populates_rewind_steps():
    script = ScriptDoc(
        trap_id="synced_reset_test",
        theme="olive_classic",
        perspective="white",
        hook="Play g4.",
        hook_moves=["g4"],
        beats=[
            BeatSpec(say="d5, bishop g2, bishop takes g4, c4, takes.", moves=["d5", "Bg2", "Bxg4", "c4", "dxc4"]),
            BeatSpec(
                say="Wait, what if he declines? Let's reset to move two and play c6, h3, e5.",
                rewind_to_ply=3,
                moves=["c6", "h3", "e5"],
                banner=BannerSpec(text="WHAT IF C6 ?", color="yellow", slot="board"),
            ),
        ],
        cta="Follow for more.",
        post=_sample_post(),
    )
    tts_data = {
        "duration": 16.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 1.2, "text": script.hook},
            {"id": "beat_0", "t_start": 1.4, "t_end": 6.5, "text": script.beats[0].say},
            {"id": "beat_1", "t_start": 6.7, "t_end": 14.0, "text": script.beats[1].say},
            {"id": "cta", "t_start": 14.2, "t_end": 15.8, "text": script.cta},
        ],
        "words": [
            {"w": "Wait,", "s": 6.7, "e": 7.0, "seg_id": "beat_1"},
            {"w": "declines?", "s": 7.8, "e": 8.2, "seg_id": "beat_1"},
            {"w": "reset", "s": 9.1, "e": 9.4, "seg_id": "beat_1"},
            {"w": "c6,", "s": 10.6, "e": 11.0, "seg_id": "beat_1"},
        ],
    }
    tl = compile_timeline(script, tts_data, min_duration=0.0)
    reset_mv = next(m for m in tl.moves if m.is_rewind and m.san == "RESET")
    # Anchored near spoken "reset" (9.05s), NOT prematurely at "Wait," (6.7s)!
    assert abs(reset_mv.t_start - 9.05) < 0.05
    # Populates exact rewind_steps for diff-based physical rewind (3 undone plies: dxc4, c4, Bxg4)
    assert len(reset_mv.rewind_steps) == 3
    # Banner waits until after RESET finishes
    what_if_banner = next(b for b in tl.banners if b.text == "WHAT IF C6 ?")
    assert what_if_banner.t_start >= reset_mv.t_end + 0.10


def test_non_disjoint_2ply_rewind_is_strictly_sequential_and_floors_post_rewind_overlays():
    script = ScriptDoc(
        trap_id="non_disjoint_rewind_test",
        theme="lavender_purple",
        perspective="white",
        hook="Watch this.",
        hook_moves=["e4", "e5"],
        beats=[
            BeatSpec(say="d4 and he takes on d4.", moves=["d4", "exd4"]),
            BeatSpec(
                say="Rewind one move. Play knight f3 instead.",
                rewind_plies=2,
                moves=["Nf3"],
                highlight_red=["e5"],
                arrows=[("f3", "e5", "yellow")],
            ),
        ],
        cta="Follow for more.",
        post=_sample_post(),
    )
    tts_data = {
        "duration": 10.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 1.6, "text": script.hook},
            {"id": "beat_0", "t_start": 1.8, "t_end": 4.0, "text": script.beats[0].say},
            {"id": "beat_1", "t_start": 4.2, "t_end": 8.0, "text": script.beats[1].say},
            {"id": "cta", "t_start": 8.2, "t_end": 9.8, "text": script.cta},
        ],
        "words": [
            {"w": "Rewind", "s": 4.2, "e": 4.5, "seg_id": "beat_1"},
            {"w": "f3", "s": 5.0, "e": 5.3, "seg_id": "beat_1"},
        ],
    }
    tl = compile_timeline(script, tts_data, min_duration=0.0)
    rws = [m for m in tl.moves if m.is_rewind]
    assert len(rws) == 2
    # Both undone moves ended on d4 (d4 and exd4), so they MUST NOT overlap
    assert rws[1].t_start >= rws[0].t_end - 1e-6

    rewind_end = rws[-1].t_end
    nf3 = next(m for m in tl.moves if m.san == "Nf3")
    # Pre-cue, highlight_red, and scripted arrow must NEVER fire before rewind finishes
    assert nf3.t_cue >= rewind_end - 1e-6
    assert all(rh["t_start"] >= rewind_end - 1e-6 for rh in tl.red_highlights)
    assert all(ar["t_start"] >= rewind_end - 1e-6 for ar in tl.arrows)


def test_en_passant_rewind_records_true_restored_pawn_square():
    script = ScriptDoc(
        trap_id="ep_rewind_test",
        theme="olive_classic",
        perspective="white",
        hook="Watch en passant.",
        hook_moves=["e4", "d5", "e5", "f5"],
        beats=[
            BeatSpec(say="Capture en passant on f6.", moves=["exf6"]),
            BeatSpec(say="Rewind one move. Play knight f3 instead.", rewind_plies=1, moves=["Nf3"]),
        ],
        cta="Follow for more.",
        post=_sample_post(),
    )
    tts_data = {
        "duration": 10.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 2.4, "text": script.hook},
            {"id": "beat_0", "t_start": 2.6, "t_end": 4.8, "text": script.beats[0].say},
            {"id": "beat_1", "t_start": 5.0, "t_end": 8.0, "text": script.beats[1].say},
            {"id": "cta", "t_start": 8.2, "t_end": 9.8, "text": script.cta},
        ],
        "words": [],
    }
    tl = compile_timeline(script, tts_data, min_duration=0.0)
    rw = next(m for m in tl.moves if m.is_rewind)
    assert len(rw.rewind_steps) == 1
    step = rw.rewind_steps[0]
    assert step["from_sq"] == "f6"
    assert step["to_sq"] == "e5"
    assert step["restored_sq"] == "f5"
    assert step["restored_piece"] == "p"
    assert step["restored_color"] == "black"


def test_monotone_alignment_prevents_capture_verb_steal_and_cascade_delay():
    from chess_videos.v2.pipeline.timeline import audit_timeline_sync

    script = ScriptDoc(
        trap_id="danish_sync_regression",
        theme="lavender_purple",
        perspective="white",
        hook="White opens e4 and Black plays e5.",
        hook_moves=["e4", "e5"],
        beats=[
            BeatSpec(
                say="Push your pawn to d4 and let him take it. Offer a second pawn on c3.",
                moves=["d4", "exd4", "c3"],
            ),
            BeatSpec(
                say=(
                    "Most players under a thousand take that too. "
                    "Leave his pawn alone and bring your bishop to c4. "
                    "He snatches pawn three on b2, and your bishop recaptures."
                ),
                moves=["dxc3", "Bc4", "cxb2", "Bxb2"],
            ),
        ],
        cta="Follow for more.",
        post=_sample_post(),
    )
    tts_data = {
        "duration": 25.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 3.0, "text": script.hook},
            {"id": "beat_0", "t_start": 5.6, "t_end": 13.1, "text": script.beats[0].say},
            {"id": "beat_1", "t_start": 13.24, "t_end": 22.47, "text": script.beats[1].say},
            {"id": "cta", "t_start": 22.6, "t_end": 24.8, "text": script.cta},
        ],
        "words": [
            {"w": "e4", "s": 0.56, "e": 1.0, "seg_id": "hook"},
            {"w": "e5.", "s": 2.02, "e": 2.5, "seg_id": "hook"},
            {"w": "Push", "s": 8.73, "e": 8.88, "seg_id": "beat_0"},
            {"w": "your", "s": 8.88, "e": 8.96, "seg_id": "beat_0"},
            {"w": "pawn", "s": 8.96, "e": 9.20, "seg_id": "beat_0"},
            {"w": "to", "s": 9.20, "e": 9.25, "seg_id": "beat_0"},
            {"w": "d4", "s": 9.25, "e": 9.82, "seg_id": "beat_0"},
            {"w": "and", "s": 10.04, "e": 10.11, "seg_id": "beat_0"},
            {"w": "let", "s": 10.12, "e": 10.22, "seg_id": "beat_0"},
            {"w": "him", "s": 10.22, "e": 10.30, "seg_id": "beat_0"},
            {"w": "take", "s": 10.30, "e": 10.53, "seg_id": "beat_0"},
            {"w": "it.", "s": 10.53, "e": 10.67, "seg_id": "beat_0"},
            {"w": "Offer", "s": 11.05, "e": 11.27, "seg_id": "beat_0"},
            {"w": "a", "s": 11.27, "e": 11.31, "seg_id": "beat_0"},
            {"w": "second", "s": 11.32, "e": 11.70, "seg_id": "beat_0"},
            {"w": "pawn", "s": 11.70, "e": 12.06, "seg_id": "beat_0"},
            {"w": "on", "s": 12.16, "e": 12.34, "seg_id": "beat_0"},
            {"w": "c3.", "s": 12.34, "e": 13.00, "seg_id": "beat_0"},
            {"w": "Most", "s": 13.24, "e": 13.40, "seg_id": "beat_1"},
            {"w": "players", "s": 13.40, "e": 13.79, "seg_id": "beat_1"},
            {"w": "take", "s": 14.43, "e": 14.63, "seg_id": "beat_1"},
            {"w": "that", "s": 14.63, "e": 14.80, "seg_id": "beat_1"},
            {"w": "too.", "s": 14.81, "e": 15.14, "seg_id": "beat_1"},
            {"w": "bishop", "s": 17.11, "e": 17.43, "seg_id": "beat_1"},
            {"w": "to", "s": 17.44, "e": 17.51, "seg_id": "beat_1"},
            {"w": "c4.", "s": 17.51, "e": 18.16, "seg_id": "beat_1"},
            {"w": "He", "s": 18.54, "e": 18.61, "seg_id": "beat_1"},
            {"w": "snatches", "s": 18.61, "e": 19.01, "seg_id": "beat_1"},
            {"w": "on", "s": 19.89, "e": 20.04, "seg_id": "beat_1"},
            {"w": "b2,", "s": 20.06, "e": 20.65, "seg_id": "beat_1"},
            {"w": "bishop", "s": 21.23, "e": 21.62, "seg_id": "beat_1"},
            {"w": "recaptures.", "s": 21.62, "e": 22.40, "seg_id": "beat_1"},
        ],
    }

    tl = compile_timeline(script, tts_data, min_duration=0.0)
    by_san = {m.san: m for m in tl.moves}
    assert abs(by_san["d4"].t_start - 9.25) < 0.15
    assert abs(by_san["exd4"].t_start - 10.30) < 0.15
    assert abs(by_san["c3"].t_start - 12.34) < 0.15
    assert abs(by_san["dxc3"].t_start - 14.43) < 0.15
    assert abs(by_san["Bc4"].t_start - 17.51) < 0.15
    assert abs(by_san["cxb2"].t_start - 20.06) < 0.15
    assert abs(by_san["Bxb2"].t_start - 21.62) < 0.15
    assert audit_timeline_sync(script, tts_data, tl) == []


def test_unanchored_move_without_verb_stays_bounded_before_next_anchor():
    from chess_videos.v2.pipeline.timeline import audit_timeline_sync

    script = ScriptDoc(
        trap_id="bounded_unanchored_test",
        theme="steel_blue",
        perspective="white",
        hook="Open e4, e5, d4.",
        hook_moves=["e4", "e5", "d4"],
        beats=[
            BeatSpec(
                say="He obliges immediately, then your bishop flies to c4.",
                moves=["exd4", "Bc4"],
            ),
            BeatSpec(say="Now develop quickly.", moves=[]),
        ],
        cta="Follow for more.",
        post=_sample_post(),
    )
    tts_data = {
        "duration": 10.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 2.5, "text": script.hook},
            {"id": "beat_0", "t_start": 3.0, "t_end": 7.5, "text": script.beats[0].say},
            {"id": "beat_1", "t_start": 7.6, "t_end": 8.1, "text": script.beats[1].say},
            {"id": "cta", "t_start": 8.2, "t_end": 9.8, "text": script.cta},
        ],
        "words": [
            {"w": "e4,", "s": 0.4, "e": 0.8, "seg_id": "hook"},
            {"w": "e5,", "s": 1.1, "e": 1.5, "seg_id": "hook"},
            {"w": "d4.", "s": 1.8, "e": 2.2, "seg_id": "hook"},
            {"w": "He", "s": 3.0, "e": 3.2, "seg_id": "beat_0"},
            {"w": "obliges", "s": 3.2, "e": 3.8, "seg_id": "beat_0"},
            {"w": "immediately,", "s": 3.8, "e": 4.6, "seg_id": "beat_0"},
            {"w": "then", "s": 5.0, "e": 5.2, "seg_id": "beat_0"},
            {"w": "your", "s": 5.2, "e": 5.4, "seg_id": "beat_0"},
            {"w": "bishop", "s": 5.4, "e": 5.9, "seg_id": "beat_0"},
            {"w": "flies", "s": 5.9, "e": 6.3, "seg_id": "beat_0"},
            {"w": "to", "s": 6.3, "e": 6.5, "seg_id": "beat_0"},
            {"w": "c4.", "s": 6.6, "e": 7.2, "seg_id": "beat_0"},
        ],
    }

    tl = compile_timeline(script, tts_data, min_duration=0.0)
    exd4 = next(m for m in tl.moves if m.san == "exd4")
    bc4 = next(m for m in tl.moves if m.san == "Bc4")
    assert exd4.t_end < bc4.t_start
    assert abs(bc4.t_start - 6.6) < 0.15
    assert audit_timeline_sync(script, tts_data, tl) == []


def test_caption_lead_eliminates_text_lag_without_overlap():
    from chess_videos.v2.pipeline.timeline import CAPTION_LEAD_S, _group_captions

    words = [
        {"w": "White", "s": 0.00, "e": 0.20, "seg_id": "hook"},
        {"w": "opens", "s": 0.21, "e": 0.45, "seg_id": "hook"},
        {"w": "e4.", "s": 0.46, "e": 0.90, "seg_id": "hook"},
        {"w": "Black", "s": 1.00, "e": 1.25, "seg_id": "hook"},
        {"w": "plays", "s": 1.26, "e": 1.50, "seg_id": "hook"},
        {"w": "e5.", "s": 1.51, "e": 1.90, "seg_id": "hook"},
    ]
    caps = _group_captions(words, {"yellow": [], "red": [], "green": []})
    assert len(caps) == 2
    assert caps[0].t_start == 0.0
    assert abs(caps[1].t_start - (1.00 - CAPTION_LEAD_S)) < 1e-6
    assert caps[0].t_end <= caps[1].t_start


def test_audit_timeline_sync_catches_beat_overflow_and_square_drift():
    from chess_videos.v2.pipeline.timeline import audit_timeline_sync

    script = ScriptDoc(
        trap_id="audit_fail_test",
        theme="steel_blue",
        perspective="white",
        hook="Play e4.",
        hook_moves=["e4"],
        beats=[
            BeatSpec(say="Answer e5.", moves=["e5"]),
            BeatSpec(say="Game on.", moves=[]),
        ],
        cta="Follow.",
        post=_sample_post(),
    )
    tts_data = {
        "duration": 6.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 1.5, "text": "Play e4."},
            {"id": "beat_0", "t_start": 1.7, "t_end": 3.0, "text": "Answer e5."},
            {"id": "beat_1", "t_start": 3.1, "t_end": 3.5, "text": "Game on."},
            {"id": "cta", "t_start": 3.6, "t_end": 5.5, "text": "Follow."},
        ],
        "words": [
            {"w": "Play", "s": 0.0, "e": 0.4, "seg_id": "hook"},
            {"w": "e4.", "s": 0.5, "e": 1.0, "seg_id": "hook"},
            {"w": "Answer", "s": 1.7, "e": 2.1, "seg_id": "beat_0"},
            {"w": "e5.", "s": 2.2, "e": 2.7, "seg_id": "beat_0"},
        ],
    }
    tl = compile_timeline(script, tts_data, min_duration=0.0)
    assert audit_timeline_sync(script, tts_data, tl) == []

    # Inject a 2.5s beat overflow + square drift on e5, caption lag, and an overlapping caption
    tl.moves[1].t_start = 5.5
    tl.moves[1].t_end = 5.74
    tl.captions[1].t_start = 2.5
    tl.captions[0].t_end = tl.captions[1].t_start + 0.2
    errs = audit_timeline_sync(script, tts_data, tl)
    assert any("overflowing segment end" in e for e in errs)
    assert any("drift" in e for e in errs)
    assert any("Caption overlap" in e for e in errs)
    assert any("lags spoken word" in e for e in errs)


def test_tactical_banner_locks_to_climax_badged_move_not_earlier_setup_capture():
    """In a 2-move beat like Kxf7 + Qxd8! ('QUEEN FOR FREE'), the banner must wait for Qxd8, not fire on Kxf7."""
    script = ScriptDoc(
        trap_id="banner_priority_test",
        theme="steel_blue",
        perspective="white",
        hook="e4, e5, d4, exd4, c3, dxc3, Bc4, cxb2, Bxb2, d5, Bxd5, c6, Bxf7+.",
        hook_moves=["e4", "e5", "d4", "exd4", "c3", "dxc3", "Bc4", "cxb2", "Bxb2", "d5", "Bxd5", "c6", "Bxf7+"],
        beats=[
            BeatSpec(
                say="When his king captures on f7, you take his queen on d8 for nothing.",
                moves=["Kxf7", "Qxd8"],
                move_badges={"Qxd8": "!"},
                banner=BannerSpec(text="QUEEN FOR FREE", color="green", slot="board"),
            ),
            BeatSpec(say="Game over.", moves=[]),
        ],
        cta="Follow.",
        post=_sample_post(),
    )
    tts_data = {
        "duration": 20.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 10.0, "text": script.hook},
            {"id": "beat_0", "t_start": 10.5, "t_end": 15.0, "text": script.beats[0].say},
            {"id": "beat_1", "t_start": 15.2, "t_end": 16.5, "text": script.beats[1].say},
            {"id": "cta", "t_start": 16.7, "t_end": 18.5, "text": script.cta},
        ],
        "words": [
            {"w": "When", "s": 10.5, "e": 10.7, "seg_id": "beat_0"},
            {"w": "his", "s": 10.7, "e": 10.9, "seg_id": "beat_0"},
            {"w": "king", "s": 10.9, "e": 11.2, "seg_id": "beat_0"},
            {"w": "captures", "s": 11.2, "e": 11.6, "seg_id": "beat_0"},
            {"w": "on", "s": 11.6, "e": 11.8, "seg_id": "beat_0"},
            {"w": "f7,", "s": 11.8, "e": 12.2, "seg_id": "beat_0"},
            {"w": "you", "s": 12.8, "e": 13.0, "seg_id": "beat_0"},
            {"w": "take", "s": 13.0, "e": 13.2, "seg_id": "beat_0"},
            {"w": "his", "s": 13.2, "e": 13.4, "seg_id": "beat_0"},
            {"w": "queen", "s": 13.4, "e": 13.7, "seg_id": "beat_0"},
            {"w": "on", "s": 13.7, "e": 13.9, "seg_id": "beat_0"},
            {"w": "d8", "s": 13.9, "e": 14.3, "seg_id": "beat_0"},
            {"w": "for", "s": 14.3, "e": 14.5, "seg_id": "beat_0"},
            {"w": "nothing.", "s": 14.5, "e": 14.9, "seg_id": "beat_0"},
        ],
    }
    tl = compile_timeline(script, tts_data, min_duration=0.0)
    kxf7 = next(m for m in tl.moves if m.san == "Kxf7")
    qxd8 = next(m for m in tl.moves if m.san == "Qxd8")
    banner = next(b for b in tl.banners if b.text == "QUEEN FOR FREE")
    assert banner.t_start == qxd8.t_end
    assert banner.t_start > kxf7.t_end + 1.0


def test_same_square_recapture_does_not_steal_later_destination_square():
    """For 'He takes, and your bishop recaptures on d4' with [exd4, Bxd4], exd4 aligns to 'takes' and Bxd4 to 'd4'."""
    from chess_videos.v2.pipeline.timeline import _align_beat_moves_to_words

    seg_words = [
        {"w": "He", "s": 10.0, "e": 10.2},
        {"w": "takes,", "s": 10.3, "e": 10.7},
        {"w": "and", "s": 11.2, "e": 11.4},
        {"w": "your", "s": 11.4, "e": 11.6},
        {"w": "bishop", "s": 11.6, "e": 12.0},
        {"w": "recaptures", "s": 12.0, "e": 12.6},
        {"w": "on", "s": 12.6, "e": 12.8},
        {"w": "d4.", "s": 12.8, "e": 13.3},
    ]
    slots = _align_beat_moves_to_words([("d4", "p", True), ("d4", "b", True)], seg_words, 10.0, 13.5)
    assert abs(slots[0] - 10.3) < 0.05
    assert abs(slots[1] - 12.8) < 0.05


def test_counterfactual_square_mention_is_skipped_for_real_move_anchor():
    """In 'Instead of c4, bring your bishop to c4', Bc4 anchors on the real played square, not the negated one."""
    from chess_videos.v2.pipeline.timeline import _align_beat_moves_to_words

    seg_words = [
        {"w": "Instead", "s": 5.0, "e": 5.4},
        {"w": "of", "s": 5.4, "e": 5.6},
        {"w": "c4,", "s": 5.6, "e": 6.0},
        {"w": "wait,", "s": 6.2, "e": 6.5},
        {"w": "bring", "s": 6.8, "e": 7.1},
        {"w": "your", "s": 7.1, "e": 7.3},
        {"w": "bishop", "s": 7.3, "e": 7.7},
        {"w": "to", "s": 7.7, "e": 7.9},
        {"w": "c4.", "s": 8.0, "e": 8.5},
    ]
    slots = _align_beat_moves_to_words([("c4", "b", False)], seg_words, 5.0, 8.8)
    assert abs(slots[0] - 8.0) < 0.05


def test_rewind_after_checkmate_clears_checkmate_banner_and_resets_camera_to_wide():
    """Even if a rewind beat occurs after a CHECKMATE beat, CHECKMATE banner and mate_low must clear before rewind."""
    from chess_videos.v2.pipeline.timeline import audit_timeline_sync

    script = ScriptDoc(
        trap_id="post_mate_rewind_clear",
        theme="forest_wood",
        perspective="black",
        hook="Opponent opens with f4? Checkmate them in five moves.",
        hook_moves=["f4", "e5"],
        beats=[
            BeatSpec(say="Take e5, push d6, take d6, bishop takes d6, knight f3, push g5, push h3.", moves=["fxe5", "d6", "exd6", "Bxd6", "Nf3", "g5", "h3"]),
            BeatSpec(
                say="Bishop to g3, and it's checkmate.",
                moves=["Bg3#"],
                hover_mate=True,
                banner=BannerSpec(text="CHECKMATE", color="red", slot="board"),
                camera="mate_low",
            ),
            BeatSpec(
                say="Rewind one move. If White stops the mate with d4 instead, push g4.",
                rewind_plies=2,
                moves=["d4", "g4"],
                banner=BannerSpec(text="WHAT IF D4 ?", color="yellow", slot="board"),
                camera="wide",
            ),
        ],
        cta="Follow for a new trap every day.",
        post=_sample_post(),
    )
    tts_data = {
        "duration": 26.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 2.4, "text": script.hook},
            {"id": "beat_0", "t_start": 2.6, "t_end": 11.0, "text": script.beats[0].say},
            {"id": "beat_1", "t_start": 11.2, "t_end": 14.5, "text": script.beats[1].say},
            {"id": "beat_2", "t_start": 16.4, "t_end": 22.0, "text": script.beats[2].say},
            {"id": "cta", "t_start": 22.4, "t_end": 25.5, "text": script.cta},
        ],
        "words": [
            {"w": "f4?", "s": 0.8, "e": 1.2, "seg_id": "hook"},
            {"w": "moves.", "s": 1.9, "e": 2.3, "seg_id": "hook"},
            {"w": "e5,", "s": 2.8, "e": 3.2, "seg_id": "beat_0"},
            {"w": "d6,", "s": 3.9, "e": 4.3, "seg_id": "beat_0"},
            {"w": "take", "s": 5.0, "e": 5.3, "seg_id": "beat_0"},
            {"w": "d6,", "s": 6.1, "e": 6.5, "seg_id": "beat_0"},
            {"w": "f3,", "s": 7.3, "e": 7.7, "seg_id": "beat_0"},
            {"w": "g5,", "s": 8.6, "e": 9.0, "seg_id": "beat_0"},
            {"w": "h3.", "s": 9.9, "e": 10.3, "seg_id": "beat_0"},
            {"w": "Bishop", "s": 11.3, "e": 11.7, "seg_id": "beat_1"},
            {"w": "to", "s": 11.7, "e": 11.9, "seg_id": "beat_1"},
            {"w": "g3,", "s": 11.9, "e": 12.4, "seg_id": "beat_1"},
            {"w": "and", "s": 12.5, "e": 12.7, "seg_id": "beat_1"},
            {"w": "it's", "s": 12.7, "e": 13.0, "seg_id": "beat_1"},
            {"w": "checkmate.", "s": 13.1, "e": 13.9, "seg_id": "beat_1"},
            {"w": "Rewind", "s": 16.4, "e": 16.8, "seg_id": "beat_2"},
            {"w": "one", "s": 16.8, "e": 17.0, "seg_id": "beat_2"},
            {"w": "move.", "s": 17.0, "e": 17.3, "seg_id": "beat_2"},
            {"w": "If", "s": 18.0, "e": 18.2, "seg_id": "beat_2"},
            {"w": "White", "s": 18.2, "e": 18.5, "seg_id": "beat_2"},
            {"w": "stops", "s": 18.5, "e": 18.8, "seg_id": "beat_2"},
            {"w": "with", "s": 18.8, "e": 19.0, "seg_id": "beat_2"},
            {"w": "d4", "s": 19.1, "e": 19.6, "seg_id": "beat_2"},
            {"w": "instead,", "s": 19.6, "e": 20.1, "seg_id": "beat_2"},
            {"w": "push", "s": 20.4, "e": 20.8, "seg_id": "beat_2"},
            {"w": "g4.", "s": 20.9, "e": 21.5, "seg_id": "beat_2"},
            {"w": "Follow", "s": 22.4, "e": 22.9, "seg_id": "cta"},
        ],
    }

    tl = compile_timeline(script, tts_data, min_duration=0.0)
    checkmate_banner = next(b for b in tl.banners if b.text == "CHECKMATE")
    rewinds = [m for m in tl.moves if m.is_rewind]
    assert len(rewinds) == 2
    # CHECKMATE banner MUST end strictly BEFORE the rewind begins!
    assert checkmate_banner.t_end < rewinds[0].t_start
    # Camera must transition from mate_low back to wide without stale t_end overlap
    mate_cam = next(c for c in tl.cameras if c.preset == "mate_low")
    wide_after = [c for c in tl.cameras if c.t_start >= mate_cam.t_end and c.preset == "wide"]
    assert len(wide_after) >= 1
    assert mate_cam.t_end <= wide_after[0].t_start
    # Post-rewind moves d4 and g4 must start after rewind finishes and sync to spoken squares
    d4_mv = next(m for m in tl.moves if m.san == "d4")
    g4_mv = next(m for m in tl.moves if m.san == "g4")
    assert d4_mv.t_start > rewinds[-1].t_end
    assert abs(d4_mv.t_start - 19.1) < 0.20
    assert abs(g4_mv.t_start - 20.9) < 0.20
    assert audit_timeline_sync(script, tts_data, tl) == []


def test_rewind_beat_tactical_banner_locks_to_trigger_move_and_sideline_question_cues_first_move():
    from chess_videos.v2.pipeline.timeline import audit_timeline_sync

    script = ScriptDoc(
        trap_id="bird_pre_climax_banner_sync_test",
        theme="forest_wood",
        perspective="black",
        hook="Opponent plays f4? Checkmate in five moves.",
        hook_moves=["f4", "e5"],
        beats=[
            BeatSpec(
                say="Take e5, push d6, take d6, bishop takes d6, knight f3, push g5.",
                moves=["fxe5", "d6", "exd6", "Bxd6", "Nf3", "g5"],
            ),
            BeatSpec(
                say="If they stop the mate with d4, simply push g4.",
                moves=["d4", "g4"],
                banner=BannerSpec(text="WHAT IF D4 ?", color="yellow", slot="board"),
                camera="wide",
            ),
            BeatSpec(
                say="Rewind one move. Most players panic and push h3. That is the fatal blunder.",
                rewind_plies=2,
                moves=["h3"],
                move_badges={"h3": "??"},
                banner=BannerSpec(text="THE BLUNDER ??", color="red", slot="board"),
                camera="zoom_kingside",
            ),
            BeatSpec(
                say="Bishop to g3, and it's checkmate.",
                moves=["Bg3#"],
                hover_mate=True,
                banner=BannerSpec(text="CHECKMATE", color="red", slot="board"),
                camera="mate_low",
            ),
        ],
        cta="Follow for a new trap every day.",
        post=_sample_post(),
    )
    tts_data = {
        "duration": 30.0,
        "segments": [
            {"id": "hook", "t_start": 0.0, "t_end": 2.4, "text": script.hook},
            {"id": "beat_0", "t_start": 2.6, "t_end": 10.5, "text": script.beats[0].say},
            {"id": "beat_1", "t_start": 10.7, "t_end": 16.0, "text": script.beats[1].say},
            {"id": "beat_2", "t_start": 16.2, "t_end": 23.0, "text": script.beats[2].say},
            {"id": "beat_3", "t_start": 23.2, "t_end": 26.5, "text": script.beats[3].say},
            {"id": "cta", "t_start": 27.0, "t_end": 29.5, "text": script.cta},
        ],
        "words": [
            {"w": "f4?", "s": 0.8, "e": 1.2, "seg_id": "hook"},
            {"w": "moves.", "s": 1.9, "e": 2.3, "seg_id": "hook"},
            {"w": "e5,", "s": 2.8, "e": 3.2, "seg_id": "beat_0"},
            {"w": "d6,", "s": 3.9, "e": 4.3, "seg_id": "beat_0"},
            {"w": "take", "s": 5.0, "e": 5.3, "seg_id": "beat_0"},
            {"w": "d6,", "s": 6.1, "e": 6.5, "seg_id": "beat_0"},
            {"w": "f3,", "s": 7.3, "e": 7.7, "seg_id": "beat_0"},
            {"w": "g5.", "s": 8.6, "e": 9.0, "seg_id": "beat_0"},
            {"w": "If", "s": 10.7, "e": 10.9, "seg_id": "beat_1"},
            {"w": "d4,", "s": 12.6, "e": 13.0, "seg_id": "beat_1"},
            {"w": "push", "s": 14.3, "e": 14.6, "seg_id": "beat_1"},
            {"w": "g4.", "s": 14.7, "e": 15.2, "seg_id": "beat_1"},
            {"w": "Rewind", "s": 16.2, "e": 16.6, "seg_id": "beat_2"},
            {"w": "one", "s": 16.6, "e": 16.8, "seg_id": "beat_2"},
            {"w": "move.", "s": 16.8, "e": 17.1, "seg_id": "beat_2"},
            {"w": "Most", "s": 17.8, "e": 18.1, "seg_id": "beat_2"},
            {"w": "panic", "s": 18.5, "e": 18.9, "seg_id": "beat_2"},
            {"w": "h3.", "s": 20.6, "e": 21.0, "seg_id": "beat_2"},
            {"w": "blunder.", "s": 22.0, "e": 22.8, "seg_id": "beat_2"},
            {"w": "g3,", "s": 24.0, "e": 24.4, "seg_id": "beat_3"},
            {"w": "checkmate.", "s": 25.0, "e": 25.8, "seg_id": "beat_3"},
            {"w": "Follow", "s": 27.0, "e": 27.5, "seg_id": "cta"},
        ],
    }

    tl = compile_timeline(script, tts_data, min_duration=0.0)
    d4_mv = next(m for m in tl.moves if m.san == "d4")
    g4_mv = next(m for m in tl.moves if m.san == "g4")
    h3_mv = next(m for m in tl.moves if m.san == "h3")
    what_if_banner = next(b for b in tl.banners if b.text == "WHAT IF D4 ?")
    blunder_banner = next(b for b in tl.banners if b.text == "THE BLUNDER ??")

    # Yellow sideline question banner must cue near d4, NOT after g4 lands
    assert what_if_banner.t_start < d4_mv.t_end
    assert what_if_banner.t_start < g4_mv.t_start

    # Red tactical banner on a rewind beat must fire on h3 landing, NOT right after rewind settles
    assert abs(blunder_banner.t_start - h3_mv.t_end) < 0.02
    assert audit_timeline_sync(script, tts_data, tl) == []

    # And audit_timeline_sync MUST catch a premature tactical banner if forced early
    blunder_banner.t_start = round(h3_mv.t_end - 2.0, 3)
    errs = audit_timeline_sync(script, tts_data, tl)
    assert any("THE BLUNDER ??" in e and "before first beat move" in e for e in errs)





