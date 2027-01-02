import json
import subprocess
from pathlib import Path

import pytest

from tools.pipeline import _source_type, finish_keep, finish_run, start_run


def test_source_type_does_not_treat_girlfriend_as_irl():
    assert _source_type({
        "title": "xQc has created the SCARIEST game in the entire WORLD.",
        "categories": ["Entertainment"],
        "tags": ["xqc girlfriend", "gta rp"],
    }) == "gaming"
    assert _source_type({"title": "IRL stream downtown", "tags": []}) == "irl"


def test_finish_run_zero_clips_writes_note_and_cleans_work(tmp_path):
    work = tmp_path / "work"
    output = tmp_path / "out"
    work.mkdir()
    (work / "candidates.json").write_text("[]", encoding="utf-8")
    (work / "transcript.json").write_text("{}", encoding="utf-8")
    (work / "notes.txt").write_text("none kept", encoding="utf-8")
    (work / "proxy.mp4").write_bytes(b"proxy")
    finish_run(work, output, kept_count=0, reason="No honest 61-75 second beat.")
    note = (output / "analysis" / "run-note.txt").read_text(encoding="utf-8")
    assert "No honest" in note
    assert (output / "analysis" / "candidates.json").exists()
    assert not work.exists()


def test_finish_run_publishes_review_pack(tmp_path):
    work = tmp_path / "work"
    output = tmp_path / "out"
    work.mkdir()
    (work / "review.json").write_text('{"candidates": []}', encoding="utf-8")
    (work / "candidates.json").write_text("[]", encoding="utf-8")
    (work / "prefill.json").write_text("[]", encoding="utf-8")
    finish_run(work, output, kept_count=1)
    assert (output / "analysis" / "review.json").exists()
    assert (output / "analysis" / "prefill.json").exists()
    assert not work.exists()


def _write_landscape(path: Path, seconds: float = 2.0) -> None:
    subprocess.check_call([
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", f"color=c=blue:s=1280x720:d={seconds}:r=30",
        "-f", "lavfi", "-i", f"sine=f=440:d={seconds}",
        "-shortest", str(path),
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def test_finish_keep_writes_clip_cover_and_copy(tmp_path, monkeypatch):
    work = tmp_path / "work"
    output = tmp_path / "out"
    work.mkdir()
    output.mkdir()
    source = tmp_path / "source.mp4"
    _write_landscape(source)

    def fake_cut(url, start, end, dest, work_dir, runner=None):
        dest = Path(dest)
        dest.write_bytes(source.read_bytes())
        return dest

    captured = {}
    from tools import edit as edit_mod
    real_export = edit_mod.export_vertical

    def spy_export(
        src, dest, layout, title, caption_lines, facecam=None, keep_chat=False, source_credit="", plan=None
    ):
        captured["caption_lines"] = list(caption_lines)
        captured["layout"] = layout
        captured["title"] = title
        captured["source_credit"] = source_credit
        return real_export(
            src,
            dest,
            layout,
            title,
            caption_lines,
            facecam=facecam,
            keep_chat=keep_chat,
            source_credit=source_credit,
            plan=plan,
        )

    monkeypatch.setattr("tools.pipeline.cut_window_with_fallback", fake_cut)
    monkeypatch.setattr("tools.pipeline.export_vertical", spy_export)

    result = finish_keep(
        work,
        output,
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        1,
        10.0,
        12.0,
        "gameplay_crop",
        "Kai Cenat Failed The Train",
        {
            "tiktok_caption": "Kai Cenat failed the train #kaicenat #gta #fyp",
            "youtube_title": "Kai Cenat Failed The Train Mission",
            "youtube_description": "Kai Cenat Failed The Train Mission\n#shorts #kaicenat",
            "hashtags": "#kaicenat #gta #shorts #fyp",
            "why": "Stranger-readable fail with an honest 68 second beat.",
            "youtube_title_alt": "Another angle",
            "pinned_comment": "Which side are you on?",
        },
        "Train Fail",
        [{"start": 10.2, "end": 11.0, "text": "oh no"}],
    )
    assert (output / "clip_01.mp4").exists()
    assert (output / "clip_01.jpg").exists()
    text = (output / "clip_01.txt").read_text(encoding="utf-8")
    assert "TikTok caption:" in text
    assert captured["caption_lines"][0]["start"] == 0.2
    assert captured["caption_lines"][0]["end"] == 1.0
    assert result["clip"] == output / "clip_01.mp4"


def test_finish_keep_builds_captions_from_transcript_when_empty(tmp_path, monkeypatch):
    work = tmp_path / "work"
    output = tmp_path / "out"
    work.mkdir()
    output.mkdir()
    source = tmp_path / "source.mp4"
    _write_landscape(source)
    (work / "transcript.json").write_text(json.dumps({
        "segments": [{
            "start": 10.0,
            "end": 12.0,
            "text": "shut the door",
            "words": [
                {"start": 10.2, "end": 10.5, "word": "shut"},
                {"start": 10.5, "end": 10.7, "word": "the"},
                {"start": 10.7, "end": 11.0, "word": "door"},
            ],
        }]
    }), encoding="utf-8")

    def fake_cut(url, start, end, dest, work_dir, runner=None):
        dest = Path(dest)
        dest.write_bytes(source.read_bytes())
        return dest

    captured = {}
    from tools import edit as edit_mod
    real_export = edit_mod.export_vertical

    def spy_export(
        src, dest, layout, title, caption_lines, facecam=None, keep_chat=False, source_credit="", plan=None
    ):
        captured["caption_lines"] = list(caption_lines)
        return real_export(
            src,
            dest,
            layout,
            title,
            caption_lines,
            facecam=facecam,
            keep_chat=keep_chat,
            source_credit=source_credit,
            plan=plan,
        )

    monkeypatch.setattr("tools.pipeline.cut_window_with_fallback", fake_cut)
    monkeypatch.setattr("tools.pipeline.export_vertical", spy_export)

    finish_keep(
        work,
        output,
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        1,
        10.0,
        12.0,
        "gameplay_crop",
        "Kai Cenat Failed The Train",
        {
            "tiktok_caption": "Kai Cenat failed the train #kaicenat #gta #fyp",
            "youtube_title": "Kai Cenat Failed The Train Mission",
            "youtube_description": "Kai Cenat Failed The Train Mission\n#shorts #kaicenat",
            "hashtags": "#kaicenat #gta #shorts #fyp",
            "why": "Stranger-readable fail with an honest 68 second beat.",
            "youtube_title_alt": "Another angle",
            "pinned_comment": "Which side are you on?",
        },
        "Train Fail",
        [],
    )
    assert captured["caption_lines"]
    assert captured["caption_lines"][0]["start"] == 0.2
    assert "shut" in captured["caption_lines"][0]["text"]


def test_finish_keep_rejects_swear_in_youtube_title(tmp_path):
    work = tmp_path / "work"
    output = tmp_path / "out"
    work.mkdir()
    output.mkdir()
    with pytest.raises(ValueError):
        finish_keep(
            work,
            output,
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            1,
            10.0,
            12.0,
            "gameplay_crop",
            "Kai Cenat Failed The Train",
            {
                "tiktok_caption": "Kai Cenat failed the train #kaicenat #gta #fyp",
                "youtube_title": "Kai Cenat Fucks Up The Train",
                "youtube_description": "Kai Cenat Failed The Train Mission\n#shorts #kaicenat",
                "hashtags": "#kaicenat #gta #shorts #fyp",
                "why": "Stranger-readable fail with an honest 68 second beat.",
                "youtube_title_alt": "Another angle",
                "pinned_comment": "Which side are you on?",
            },
            "Train Fail",
            [],
        )


def test_finish_keep_retries_medium_when_window_speech_unreadable(tmp_path, monkeypatch):
    work = tmp_path / "work"
    output = tmp_path / "out"
    work.mkdir()
    output.mkdir()
    source = tmp_path / "source.mp4"
    _write_landscape(source)
    (work / "transcript.json").write_text(json.dumps({
        "segments": [{
            "start": 10.0,
            "end": 12.0,
            "text": "...",
            "words": [],
        }]
    }), encoding="utf-8")

    def fake_cut(url, start, end, dest, work_dir, runner=None):
        dest = Path(dest)
        dest.write_bytes(source.read_bytes())
        return dest

    captured = {}
    from tools import edit as edit_mod
    real_export = edit_mod.export_vertical

    def spy_export(
        src, dest, layout, title, caption_lines, facecam=None, keep_chat=False, source_credit="", plan=None
    ):
        captured["caption_lines"] = list(caption_lines)
        return real_export(
            src,
            dest,
            layout,
            title,
            caption_lines,
            facecam=facecam,
            keep_chat=keep_chat,
            source_credit=source_credit,
            plan=plan,
        )

    def fake_transcribe(audio_path, model_size="small"):
        captured["model_size"] = model_size
        captured["audio_path"] = Path(audio_path)
        return {
            "language": "en",
            "segments": [{
                "start": 0.2,
                "end": 1.0,
                "text": "no way",
                "words": [
                    {"start": 0.2, "end": 0.5, "word": "no"},
                    {"start": 0.5, "end": 1.0, "word": "way"},
                ],
            }],
        }

    monkeypatch.setattr("tools.pipeline.cut_window_with_fallback", fake_cut)
    monkeypatch.setattr("tools.pipeline.export_vertical", spy_export)
    monkeypatch.setattr("tools.pipeline.transcribe_audio", fake_transcribe)

    finish_keep(
        work,
        output,
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        1,
        10.0,
        12.0,
        "gameplay_crop",
        "Kai Cenat Failed The Train",
        {
            "tiktok_caption": "Kai Cenat failed the train #kaicenat #gta #fyp",
            "youtube_title": "Kai Cenat Failed The Train Mission",
            "youtube_description": "Kai Cenat Failed The Train Mission\n#shorts #kaicenat",
            "hashtags": "#kaicenat #gta #shorts #fyp",
            "why": "Stranger-readable fail with an honest 68 second beat.",
            "youtube_title_alt": "Another angle",
            "pinned_comment": "Which side are you on?",
        },
        "Train Fail",
        [],
    )
    assert captured["model_size"] == "medium.en"
    assert captured["audio_path"].exists()
    assert captured["caption_lines"]
    assert captured["caption_lines"][0]["start"] == 0.2
    assert "no" in captured["caption_lines"][0]["text"]


def test_start_run_prepares_then_scans(tmp_path, monkeypatch):
    work = tmp_path / "work"
    output = tmp_path / "out"
    work.mkdir()
    output.mkdir()
    (work / "transcript.json").write_text(json.dumps({
        "segments": [{"start": 0.0, "end": 2.0, "text": "hello", "words": [
            {"start": 0.0, "end": 0.4, "word": "hello"},
        ]}]
    }), encoding="utf-8")
    (work / "candidates.json").write_text(json.dumps([
        {"start": 0.0, "end": 70.0, "peak": 10.0, "signals": ["audio"], "score": 1.0}
    ]), encoding="utf-8")

    def fake_prepare(url, override=None):
        return {"work_dir": work, "output_dir": output, "meta": {"title": "demo"}, "zero": False}

    scanned = {}

    def fake_scan(work_dir):
        scanned["work_dir"] = Path(work_dir)
        return Path(work_dir) / "candidates.json"

    monkeypatch.setattr("tools.pipeline.prepare_run", fake_prepare)
    monkeypatch.setattr("tools.pipeline.run_scan", fake_scan)

    result = start_run("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert scanned["work_dir"] == work
    assert result["work_dir"] == work
    assert result["output_dir"] == output
    assert (work / "prefill.json").exists()
    prefill = json.loads((work / "prefill.json").read_text(encoding="utf-8"))
    assert prefill[0]["muted"] is False


def test_finish_keep_extracts_clean_cover_from_window_not_burned_clip(tmp_path, monkeypatch):
    work = tmp_path / "work"
    output = tmp_path / "out"
    work.mkdir()
    output.mkdir()
    source = tmp_path / "source.mp4"
    _write_landscape(source)

    def fake_cut(url, start, end, dest, work_dir, runner=None):
        dest = Path(dest)
        dest.write_bytes(source.read_bytes())
        return dest

    called = {}
    from tools import edit as edit_mod
    real_clean = edit_mod.export_clean_frame

    def spy_clean(src, dest, layout, timestamp, facecam=None, keep_chat=False, plan=None):
        called["src"] = Path(src)
        return real_clean(src, dest, layout, timestamp, facecam=facecam, keep_chat=keep_chat, plan=plan)

    monkeypatch.setattr("tools.pipeline.cut_window_with_fallback", fake_cut)
    monkeypatch.setattr("tools.pipeline.export_clean_frame", spy_clean)

    finish_keep(
        work,
        output,
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        1,
        10.0,
        12.0,
        "gameplay_crop",
        "THE ELEVATOR WON'T MOVE",
        {
            "tiktok_caption": "Stalled elevator #gaming #shorts",
            "youtube_title": "The Elevator Will Not Move",
            "youtube_description": "Stalled elevator run.",
            "hashtags": "#gaming #shorts",
            "why": "Complete escape beat.",
            "youtube_title_alt": "Another angle",
            "pinned_comment": "Which side are you on?",
        },
        "DEAD ELEVATOR",
        [{"start": 10.0, "end": 12.0, "text": "OKAY UM"}],
    )
    assert called["src"].name == "window_01.mp4"


def test_format_source_credit_uses_original_platform_and_channel():
    from tools.pipeline import _format_source_credit

    assert _format_source_credit(
        "https://www.youtube.com/watch?v=abc",
        {"uploader_id": "@xQcOW"},
    ) == "YOUTUBE.COM/@XQCOW"
    assert _format_source_credit(
        "https://www.twitch.tv/videos/123",
        {"uploader": "xQc"},
    ) == "TWITCH.TV/XQC"
    assert _format_source_credit(
        "https://kick.com/xqc/videos/123",
        {"channel": "xqc"},
    ) == "KICK.COM/XQC"
    assert _format_source_credit(
        "https://www.youtube.com/watch?v=abc",
        {"uploader_id": "UC1234567890123456789012", "channel": "xQc Clips"},
    ) == "YOUTUBE.COM/@XQCCLIPS"
    assert _format_source_credit("https://example.com/video", {"channel": "foo"}) == ""
    assert _format_source_credit("https://www.twitch.tv/videos/123", {}) == ""


def test_finish_keep_always_runs_pass2_medium_en_and_reports_coherence_warnings(tmp_path, monkeypatch):
    work = tmp_path / "work"
    output = tmp_path / "out"
    work.mkdir()
    output.mkdir()
    source = tmp_path / "source.mp4"
    _write_landscape(source, seconds=2.0)
    (work / "meta.json").write_text(
        json.dumps({"channel": "xQc", "title": "xQc AI Battle Royale"}),
        encoding="utf-8",
    )
    (work / "transcript.json").write_text(
        json.dumps({"segments": [{"start": 2187.0, "end": 2189.0, "text": "low keto"}]}),
        encoding="utf-8",
    )

    def fake_cut_segments(url, segments, dest, work_dir, runner=None):
        dest = Path(dest)
        dest.write_bytes(source.read_bytes())
        return dest

    captured = {}

    def fake_transcribe(
        audio_path,
        model_size="small",
        language=None,
        beam_size=None,
        vad_filter=None,
        condition_on_previous_text=None,
        initial_prompt=None,
    ):
        captured["model_size"] = model_size
        captured["language"] = language
        captured["beam_size"] = beam_size
        captured.setdefault("prompts", []).append(initial_prompt)
        return {
            "language": "en",
            "segments": [{
                "start": 0.2,
                "end": 1.2,
                "text": "low-key though",
                "words": [
                    {"start": 0.2, "end": 0.6, "word": "low-key"},
                    {"start": 0.6, "end": 1.2, "word": "though"},
                ],
            }],
        }

    monkeypatch.setattr("tools.pipeline.cut_segments_with_fallback", fake_cut_segments)
    monkeypatch.setattr("tools.pipeline.transcribe_audio", fake_transcribe)

    result = finish_keep(
        work,
        output,
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        2,
        None,
        None,
        "gameplay_crop",
        "",
        {
            "tiktok_caption": "xQc AI hijacked his PC 😭 #xqc #ai #vibecoding",
            "youtube_title": "xQc AI Hijacks His Main PC 😭",
            "youtube_description": "xQc AI chaos #shorts #xqc",
            "hashtags": "#shorts #xqc #ai",
            "why": "Standalone panic beat.",
            "youtube_title_alt": "Another angle",
            "pinned_comment": "Which side are you on?",
        },
        "NOT THIS PC",
        [],
        segments="2132.0-2145.2,2187.4-2220.2",
        red_phrases=["low-key though"],
    )
    assert captured["model_size"] == "medium.en"
    assert captured["language"] == "en"
    assert captured["beam_size"] == 5
    with_names, without = captured["prompts"]
    assert "xQc" in with_names and without is None
    assert result["coherence_warnings"]
    assert "42.2s" in result["coherence_warnings"][0]
