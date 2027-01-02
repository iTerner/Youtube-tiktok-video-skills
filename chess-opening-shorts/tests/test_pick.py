import io
import json
from pathlib import Path
import chess
import chess.pgn
import pytest
from chess_videos.v2.pipeline.pick import (
    DEFAULT_LIBRARY,
    THEMES,
    load_library,
    load_used,
    pick_traps,
)


def test_library_has_40_legal_traps_with_valid_mates():
    lib = load_library(DEFAULT_LIBRARY)
    assert len(lib) == 40
    ids = [t.id for t in lib]
    assert len(ids) == len(set(ids)), "Duplicate trap IDs"
    for trap in lib:
        game = chess.pgn.read_game(io.StringIO(trap.pgn_main))
        assert game is not None, f"Unparseable PGN: {trap.id}"
        assert not game.errors, f"PGN errors in {trap.id}: {game.errors}"
        board = game.board()
        moves = list(game.mainline_moves())
        assert len(moves) >= 6, f"Trap too short ({len(moves)} plies): {trap.id}"
        for mv in moves:
            assert mv in board.legal_moves, f"Illegal move in {trap.id}: {mv}"
            board.push(mv)
        if trap.claim_type == "mate":
            assert board.is_checkmate(), (
                f"Trap {trap.id} claims mate but does not end in checkmate"
            )
        if trap.pgn_sideline:
            side_game = chess.pgn.read_game(io.StringIO(trap.pgn_sideline))
            assert side_game is not None, f"Unparseable sideline PGN: {trap.id}"
            assert not side_game.errors, (
                f"Sideline PGN errors in {trap.id}: {side_game.errors}"
            )
            side_board = side_game.board()
            for mv in side_game.mainline_moves():
                assert mv in side_board.legal_moves, (
                    f"Illegal sideline move in {trap.id}: {mv}"
                )
                side_board.push(mv)


def test_pick_traps_excludes_used_and_rotates_themes(tmp_path):
    used = tmp_path / "used.json"
    used.write_text(json.dumps(["damiano_defense", "danish_gambit"]), encoding="utf-8")
    picks = pick_traps(
        count=4,
        library_path=DEFAULT_LIBRARY,
        used_path=used,
        seed=42,
    )
    assert len(picks) == 4
    picked_ids = [p["trap"].id for p in picks]
    assert "damiano_defense" not in picked_ids
    assert "danish_gambit" not in picked_ids
    assert len(set(picked_ids)) == 4
    themes = [p["theme"] for p in picks]
    assert len(set(themes)) == 4
    for th in themes:
        assert th in THEMES


def test_pick_traps_raises_when_insufficient_unused(tmp_path):
    used = tmp_path / "used.json"
    all_ids = [t.id for t in load_library(DEFAULT_LIBRARY)]
    used.write_text(json.dumps(all_ids[:-1]), encoding="utf-8")
    with pytest.raises(ValueError, match="Only 1 unused traps left"):
        pick_traps(count=2, library_path=DEFAULT_LIBRARY, used_path=used, seed=1)


def test_load_used_handles_missing_file(tmp_path):
    missing = tmp_path / "nonexistent.json"
    assert load_used(missing) == []


def test_humor_library_all_legal_traps_with_valid_mates_and_sidelines():
    from chess_videos.v2.pipeline.pick import DEFAULT_HUMOR_LIBRARY, load_humor_library

    humor_lib = load_humor_library(DEFAULT_HUMOR_LIBRARY)
    assert len(humor_lib) >= 8
    serious_ids = {t.id for t in load_library(DEFAULT_LIBRARY)}
    humor_ids = [t.id for t in humor_lib]
    assert len(humor_ids) == len(set(humor_ids)), "Duplicate humor trap IDs"
    assert not (set(humor_ids) & serious_ids), "Humor trap ID collides with serious library"
    for trap in humor_lib:
        assert trap.style == "humor"
        game = chess.pgn.read_game(io.StringIO(trap.pgn_main))
        assert game is not None and not game.errors, f"Bad PGN in {trap.id}"
        board = game.board()
        moves = list(game.mainline_moves())
        assert len(moves) >= 6, f"Humor trap too short: {trap.id}"
        for mv in moves:
            assert mv in board.legal_moves, f"Illegal move in {trap.id}: {mv}"
            board.push(mv)
        if trap.claim_type == "mate":
            assert board.is_checkmate(), f"Humor trap {trap.id} claims mate but is not checkmate"
        if trap.pgn_sideline:
            sg = chess.pgn.read_game(io.StringIO(trap.pgn_sideline))
            assert sg is not None and not sg.errors
            sb = sg.board()
            side_moves = list(sg.mainline_moves())
            for mv in side_moves:
                assert mv in sb.legal_moves
                sb.push(mv)
            common_prefix = 0
            for a, b in zip(moves, side_moves):
                if a == b:
                    common_prefix += 1
                else:
                    break
            assert trap.rewind_from_ply == common_prefix, (
                f"Humor trap {trap.id} rewind_from_ply={trap.rewind_from_ply} "
                f"does not match actual branch ply {common_prefix}"
            )


def test_pick_traps_auto_triggers_humor_every_sixth_video_and_supports_overrides(tmp_path):
    used = tmp_path / "used.json"
    used.write_text(json.dumps([]), encoding="utf-8")
    picks = pick_traps(count=6, library_path=DEFAULT_LIBRARY, used_path=used, seed=7, style="auto")
    styles = [p["style"] for p in picks]
    assert styles == ["serious", "serious", "serious", "serious", "serious", "humor"]

    humor_only = pick_traps(count=2, library_path=DEFAULT_LIBRARY, used_path=used, seed=7, style="humor")
    assert [p["style"] for p in humor_only] == ["humor", "humor"]

    serious_only = pick_traps(count=6, library_path=DEFAULT_LIBRARY, used_path=used, seed=7, style="serious")
    assert all(p["style"] == "serious" for p in serious_only)

