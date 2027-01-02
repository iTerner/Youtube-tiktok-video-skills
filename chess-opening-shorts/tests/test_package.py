import json
from chess_videos.v2.pipeline.script_schema import PostMetadata
from chess_videos.v2.pipeline.package import mark_trap_used, write_post_files


def test_write_post_files_formats_tiktok_and_youtube_sections(tmp_path):
    meta = PostMetadata(
        tiktok_title="Give Away Your Knight on Move 3?!",
        tiktok_description="If he guards his pawn with f6, give him your knight. Save it! #chess #chesstips #chesstraps",
        youtube_title="If They Play f6, Sacrifice Your Knight (Damiano's Defense Trap) #shorts",
        youtube_description="Damiano's Defense trap in 60 seconds.\nSave it for your next game!\n#chess #shorts #chesstraps",
        hashtags=["#chess", "#chesstips", "#chesstraps"],
    )
    txt_path, json_path = write_post_files(meta, tmp_path)
    content = txt_path.read_text(encoding="utf-8")
    assert "TIKTOK TITLE" in content
    assert "TIKTOK DESCRIPTION" in content
    assert "YOUTUBE SHORTS TITLE" in content
    assert "YOUTUBE SHORTS DESCRIPTION" in content
    assert len(meta.youtube_title) <= 100
    assert json.loads(json_path.read_text(encoding="utf-8"))["youtube_title"] == meta.youtube_title


def test_mark_trap_used_is_idempotent(tmp_path):
    used = tmp_path / "used.json"
    used.write_text("[]", encoding="utf-8")
    mark_trap_used("damiano_defense", used)
    mark_trap_used("damiano_defense", used)
    assert json.loads(used.read_text(encoding="utf-8")) == ["damiano_defense"]
