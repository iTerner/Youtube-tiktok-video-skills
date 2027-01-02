from chess_videos.v2.pipeline.script_schema import BeatSpec, PostMetadata, ScriptDoc
from chess_videos.v2.pipeline.verify import verify_script_moves


def _post() -> PostMetadata:
    return PostMetadata(
        tiktok_title="Quick Checkmate Trap in 4 Moves",
        tiktok_description="Scholar's mate trap explained fast. Save it for your next game! #chess #chesstips #chesstraps",
        youtube_title="The Fastest Checkmate Trap for Beginners (4 Moves) #shorts",
        youtube_description="Learn Scholar's Mate in 4 moves.\n#chess #shorts #chesstraps",
        hashtags=["#chess", "#chesstips", "#chesstraps"],
    )


def test_verify_valid_mate_script_passes():
    doc = ScriptDoc(
        trap_id="scholars_mate",
        hook="Checkmate in 4 moves.",
        beats=[
            BeatSpec(say="e4, e5.", moves=["e4", "e5"]),
            BeatSpec(say="Bishop c4, knight c6.", moves=["Bc4", "Nc6"]),
            BeatSpec(say="Queen h5, knight f6.", moves=["Qh5", "Nf6"]),
            BeatSpec(say="Queen takes f7, mate.", moves=["Qxf7#"], hover_mate=True),
        ],
        post=_post(),
    )
    report = verify_script_moves(doc, use_stockfish=False)
    assert report.ok is True
    assert report.is_checkmate is True
    assert report.errors == []


def test_verify_rejects_illegal_move():
    doc = ScriptDoc(
        trap_id="bad_trap",
        hook="Illegal move test.",
        beats=[
            BeatSpec(say="e4, e5.", moves=["e4", "e5"]),
            BeatSpec(say="Queen to h8!", moves=["Qh8"]),
        ],
        post=_post(),
    )
    report = verify_script_moves(doc, use_stockfish=False)
    assert report.ok is False
    assert any("Qh8" in e for e in report.errors)


def test_verify_handles_rewind_sideline():
    doc = ScriptDoc(
        trap_id="rewind_test",
        hook="Test rewind.",
        beats=[
            BeatSpec(say="e4, e5, Nf3, Nc6.", moves=["e4", "e5", "Nf3", "Nc6"]),
            BeatSpec(say="Rewind one move, play d6 instead.", rewind_plies=1, moves=["d6"]),
        ],
        post=_post(),
    )
    report = verify_script_moves(doc, use_stockfish=False)
    assert report.ok is True
    assert report.errors == []


def test_verify_allows_compound_word_hyphen_like_trade_off():
    doc = ScriptDoc(
        trap_id="compound_word_ok",
        hook="Learn this sharp trade-off in the opening.",
        beats=[
            BeatSpec(say="Play e4, and Black answers e5.", moves=["e4", "e5"]),
            BeatSpec(say="This counter-attack wins fast.", moves=["Nf3"]),
        ],
        post=_post(),
    )
    report = verify_script_moves(doc, use_stockfish=False)
    assert report.ok is True
    assert report.errors == []


def test_verify_rejects_forbidden_dashes_and_bad_punctuation():
    from chess_videos.v2.pipeline.verify import validate_text_hygiene

    assert validate_text_hygiene("beat_0", "Clean trade-off sentence.") == []
    assert validate_text_hygiene("beat_0", "Can you see the mate in one?") == []

    # Forbidden dashes / hyphens
    assert validate_text_hygiene("beat_0", "Wait - look at f7.")
    assert validate_text_hygiene("beat_0", "Wait -- look at f7.")
    assert validate_text_hygiene("beat_0", "Wait — look at f7.")
    assert validate_text_hygiene("beat_0", "Wait – look at f7.")
    assert validate_text_hygiene("beat_0", "Win in 7-move style.")
    assert validate_text_hygiene("beat_0", "Check- right now.")
    assert validate_text_hygiene("beat_0", "-Check right now.")

    # Forbidden punctuation / formatting
    assert validate_text_hygiene("beat_0", "Watch this: queen to h5.")
    assert validate_text_hygiene("beat_0", "Play e4; then Nf3.")
    assert validate_text_hygiene("beat_0", "Missing period at the end")
    assert validate_text_hygiene("beat_0", "Bad space before comma , here.")
    assert validate_text_hygiene("beat_0", "Missing space after comma,here.")
    assert validate_text_hygiene("beat_0", "Double exclamation!!")
    assert validate_text_hygiene("beat_0", "First sentence. second starts lowercase.")
    # Quoted sentence followed by lowercase start + non-ASCII hyphen variants
    assert validate_text_hygiene("beat_0", 'He asked, "Can you see it?" white plays f7.')
    assert validate_text_hygiene("beat_0", "Wait \u2010 look at f7.")
    assert validate_text_hygiene("beat_0", "Check\u2011mate.")


def test_verify_handles_rewind_to_ply_and_rejects_unshown_multi_move_sidelines():
    # Valid: rewind_to_ply jumps back >2 plies and plays the decline moves live
    valid_doc = ScriptDoc(
        trap_id="rousseau_rewind_live",
        perspective="black",
        hook="Punish the Italian Game on move three.",
        hook_moves=["e4", "e5", "Nf3", "Nc6", "Bc4"],
        beats=[
            BeatSpec(say="Strike back with f5, offering a free pawn.", moves=["f5"]),
            BeatSpec(say="If White plays Nc3, take on e4 and fork with d5.", moves=["Nc3", "fxe4", "Nxe4", "d5"]),
            BeatSpec(
                say="Let's rewind to move three. If White ignores the bait with d3, play knight f6, White castles, and bishop c5.",
                rewind_to_ply=6,
                moves=["d3", "Nf6", "O-O", "Bc5"],
            ),
        ],
        caveat="",
        post=_post(),
    )
    rep = verify_script_moves(valid_doc, use_stockfish=False)
    assert rep.ok is True, f"Expected ok, got errors: {rep.errors}"

    # Invalid: caveat mentions 3 squares without showing them on the board
    bad_caveat_doc = ScriptDoc(
        trap_id="bad_caveat_sideline",
        perspective="black",
        hook="Punish the Italian Game on move three.",
        hook_moves=["e4", "e5", "Nf3", "Nc6", "Bc4"],
        beats=[
            BeatSpec(say="Strike back with f5.", moves=["f5"]),
            BeatSpec(say="White plays Nc3 and you take e4.", moves=["Nc3", "fxe4"]),
        ],
        caveat="If White declines with d3 instead, develop knight f6 and bishop c5 for an attack.",
        post=_post(),
    )
    rep_bad_cav = verify_script_moves(bad_caveat_doc, use_stockfish=False)
    assert rep_bad_cav.ok is False
    assert any("caveat" in e and "rewind_to_ply" in e for e in rep_bad_cav.errors)

    # Invalid: moves=[] beat talks about >= 3 squares without replaying the board
    bad_empty_beat = ScriptDoc(
        trap_id="bad_empty_sideline",
        perspective="black",
        hook="Punish the Italian Game on move three.",
        hook_moves=["e4", "e5", "Nf3", "Nc6", "Bc4"],
        beats=[
            BeatSpec(say="Strike back with f5.", moves=["f5"]),
            BeatSpec(
                say="If White ignores it with d3, you play f6 and c5 and crush them.",
                moves=[],
            ),
        ],
        post=_post(),
    )
    rep_bad_beat = verify_script_moves(bad_empty_beat, use_stockfish=False)
    assert rep_bad_beat.ok is False
    assert any("rewind_to_ply" in e for e in rep_bad_beat.errors)

    # Invalid: rewind_to_ply out of bounds
    bad_bounds = ScriptDoc(
        trap_id="bad_rewind_bounds",
        hook="Play e4 and e5.",
        beats=[
            BeatSpec(say="Play e4 and e5.", moves=["e4", "e5"]),
            BeatSpec(say="Rewind too far.", rewind_to_ply=5, moves=["Nf3"]),
        ],
        post=_post(),
    )
    rep_bounds = verify_script_moves(bad_bounds, use_stockfish=False)
    assert rep_bounds.ok is False
    assert any("rewind_to_ply" in e for e in rep_bounds.errors)

    # Invalid: beat WITH moves still describes >= 3 unplayed sideline squares in narration
    bad_mixed_beat = ScriptDoc(
        trap_id="bad_mixed_sideline",
        hook="Play e4 and e5.",
        beats=[
            BeatSpec(say="Play e4 and e5.", moves=["e4", "e5"]),
            BeatSpec(
                say="Knight to f3. If Black had ignored it with d6, you play c4, he plays f6, and bishop b5.",
                moves=["Nf3"],
            ),
        ],
        post=_post(),
    )
    rep_mixed = verify_script_moves(bad_mixed_beat, use_stockfish=False)
    assert rep_mixed.ok is False
    assert any("unplayed squares" in e for e in rep_mixed.errors)

    # Valid: beat with 1 played move + 2 unplayed hypothetical squares (e.g. Damiano Qh5+ / g6 / e5)
    ok_two_hypo = ScriptDoc(
        trap_id="ok_two_hypothetical",
        hook="Play e4 and e5.",
        beats=[
            BeatSpec(say="Play e4, e5, knight f3, f6, knight takes e5, pawn takes e5.", moves=["e4", "e5", "Nf3", "f6", "Nxe5", "fxe5"]),
            BeatSpec(
                say="Queen to h5. If he blocks with g6, you take e5 with check.",
                moves=["Qh5+"],
            ),
        ],
        post=_post(),
    )
    rep_two = verify_script_moves(ok_two_hypo, use_stockfish=False)
    assert rep_two.ok is True, f"Expected <=2 unplayed squares to pass, got {rep_two.errors}"


def test_verify_rejects_post_checkmate_caveat_and_non_rewind_beat():
    # Exact bird_fools_trap regression: 2-move caveat after checkmate MUST fail
    post_mate_caveat = ScriptDoc(
        trap_id="bird_fools_trap_bad_caveat",
        perspective="black",
        hook="Opponent opens with f4? Checkmate them in five moves as Black.",
        hook_moves=["f4", "e5"],
        beats=[
            BeatSpec(say="They take on e5, push d6.", moves=["fxe5", "d6"]),
            BeatSpec(say="They take d6, bishop takes d6.", moves=["exd6", "Bxd6"]),
            BeatSpec(say="Knight to f3, push g5.", moves=["Nf3", "g5"]),
            BeatSpec(say="They push h3.", moves=["h3"]),
            BeatSpec(say="Bishop to g3, and it's checkmate.", moves=["Bg3#"], hover_mate=True),
        ],
        caveat="If White stops the mate with d4 instead, simply push g4 and keep attacking their kingside.",
        post=_post(),
    )
    rep = verify_script_moves(post_mate_caveat, use_stockfish=False)
    assert rep.ok is False
    assert any("caveat" in e and "post-checkmate" in e for e in rep.errors)

    # Non-rewind beat after checkmate MUST fail
    post_mate_beat = ScriptDoc(
        trap_id="bird_fools_trap_bad_beat",
        perspective="black",
        hook="Opponent opens with f4? Checkmate them in five moves as Black.",
        hook_moves=["f4", "e5"],
        beats=[
            BeatSpec(say="They take on e5, push d6.", moves=["fxe5", "d6"]),
            BeatSpec(say="They take d6, bishop takes d6.", moves=["exd6", "Bxd6"]),
            BeatSpec(say="Knight to f3, push g5.", moves=["Nf3", "g5"]),
            BeatSpec(say="They push h3.", moves=["h3"]),
            BeatSpec(say="Bishop to g3, and it's checkmate.", moves=["Bg3#"], hover_mate=True),
            BeatSpec(say="Wait, what if they play d4 instead?", moves=[]),
        ],
        caveat="",
        post=_post(),
    )
    rep_beat = verify_script_moves(post_mate_beat, use_stockfish=False)
    assert rep_beat.ok is False
    assert any("already in checkmate" in e for e in rep_beat.errors)

    # Valid Pre-Climax Rewind structure: sideline BEFORE checkmate -> rewind_plies=2 -> h3?? -> Bg3# with caveat=""
    valid_pre_climax = ScriptDoc(
        trap_id="bird_fools_trap_pre_climax_rewind",
        perspective="black",
        hook="Opponent opens with f4? Checkmate them in five moves as Black.",
        hook_moves=["f4", "e5"],
        beats=[
            BeatSpec(say="They take on e5, push d6.", moves=["fxe5", "d6"]),
            BeatSpec(say="They take d6, bishop takes d6.", moves=["exd6", "Bxd6"]),
            BeatSpec(say="Knight to f3, push g5.", moves=["Nf3", "g5"]),
            BeatSpec(say="If White stops the mate with d4, simply push g4 and attack.", moves=["d4", "g4"]),
            BeatSpec(say="Rewind one move. Most players panic and push h3.", rewind_plies=2, moves=["h3"]),
            BeatSpec(say="Mate in one. Can you see it? Bishop to g3, and it's checkmate.", moves=["Bg3#"], hover_mate=True),
        ],
        caveat="",
        post=_post(),
    )
    rep_ok = verify_script_moves(valid_pre_climax, use_stockfish=False)
    assert rep_ok.ok is True, f"Expected pre-climax rewind to pass, got {rep_ok.errors}"
    assert rep_ok.is_checkmate is True

