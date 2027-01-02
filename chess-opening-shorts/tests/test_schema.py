import pytest
from pydantic import ValidationError
from chess_videos.v2.pipeline.script_schema import (
    BannerSpec,
    BeatSpec,
    PostMetadata,
    ScriptDoc,
    TrapEntry,
)


def _valid_post() -> dict:
    return {
        "tiktok_title": "The 7-Move Trap Beginners Always Fall For",
        "tiktok_description": (
            "Give away a pawn on move 3 and watch them blunder mate. "
            "Do you know the name of this gambit? Save it for your next game. "
            "#chess #chesstips #chessforbeginners #chesstraps"
        ),
        "youtube_title": "This 7-Move Chess Trap Destroys Beginners (Blackburne Shilling) #shorts",
        "youtube_description": (
            "Learn the Blackburne Shilling Gambit trap in 60 seconds.\n"
            "If they trade knights instead, just play a normal game.\n"
            "#chess #chesstraps #shorts"
        ),
        "hashtags": ["#chess", "#chesstips", "#chessforbeginners", "#chesstraps"],
    }


def test_post_metadata_rejects_youtube_title_over_100_chars():
    data = _valid_post()
    data["youtube_title"] = "A" * 101
    with pytest.raises(ValidationError):
        PostMetadata(**data)


def test_post_metadata_accepts_youtube_title_at_100_chars():
    data = _valid_post()
    data["youtube_title"] = "A" * 100
    meta = PostMetadata(**data)
    assert len(meta.youtube_title) == 100


def test_script_doc_validates_complete_payload():
    doc = ScriptDoc(
        trap_id="blackburne_shilling",
        theme="steel_blue",
        perspective="black",
        hook="Give away a pawn on move 3 and see if he takes it.",
        beats=[
            BeatSpec(
                say="e4, e5. Knight f3, knight c6.",
                moves=["e4", "e5", "Nf3", "Nc6"],
            ),
            BeatSpec(
                say="Knight to f3, and it's mate.",
                moves=["Nf3#"],
                hover_mate=True,
                banner=BannerSpec(text="CHECKMATE", color="red", slot="board"),
                camera="mate_low",
            ),
        ],
        caveat="If he trades knights instead, just play a normal game.",
        cta="Follow for a new trap every day.",
        keywords={"yellow": ["f3"], "red": ["mate"], "green": ["free"]},
        post=PostMetadata(**_valid_post()),
    )
    assert doc.trap_id == "blackburne_shilling"
    assert doc.beats[1].hover_mate is True


def test_trap_entry_requires_valid_perspective():
    with pytest.raises(ValidationError):
        TrapEntry(
            id="bad",
            name="Bad",
            perspective="sideways",
            pgn_main="1. e4 e5",
            claim_type="mate",
        )
