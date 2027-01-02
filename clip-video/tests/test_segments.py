import json
import subprocess
from pathlib import Path

import pytest

from tools.captions import caption_lines_for_segments, remap_captions_for_segments
from tools.cut import concat_segments, cut_segments_with_fallback, parse_segments
from tools.edit import probe_export
from tools.pipeline import finish_keep


def _make_video(path: Path, seconds: float = 8.0, color: str = "blue") -> None:
    subprocess.check_call(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", f"color=c={color}:s=640x360:d={seconds}:r=30",
            "-f", "lavfi", "-i", f"sine=f=440:d={seconds}",
            "-shortest", str(path),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def test_parse_segments_formats_and_validation():
    assert parse_segments("10.5-20, 30-45.5") == [(10.5, 20.0), (30.0, 45.5)]
    assert parse_segments("15:38.5-15:58.0,16:08.0-16:35.0") == [(938.5, 958.0), (968.0, 995.0)]
    assert parse_segments("0:15:38.5-0:15:58.0") == [(938.5, 958.0)]
    assert parse_segments("[[10, 20], [30, 40]]") == [(10.0, 20.0), (30.0, 40.0)]
    assert parse_segments([{"start": 1, "end": 5}, {"start": 8, "end": 12}]) == [(1.0, 5.0), (8.0, 12.0)]
    assert parse_segments("") == []
    assert parse_segments(None) == []

    with pytest.raises(ValueError):
        parse_segments("20-10")
    with pytest.raises(ValueError):
        parse_segments("10-25,20-30")
    with pytest.raises(ValueError):
        parse_segments("-5-10")
    with pytest.raises(ValueError):
        parse_segments("not_a_segment")
    with pytest.raises(ValueError):
        parse_segments("15:75-16:00")


def test_concat_segments_stitches_exact_duration(tmp_path):
    src = tmp_path / "src.mp4"
    dest = tmp_path / "stitched.mp4"
    _make_video(src, seconds=8.0)

    concat_segments(src, [(1.0, 3.0), (5.0, 7.5)], dest, base_offset=0.0)
    info = probe_export(dest)
    assert abs(info["duration"] - 4.5) < 0.25


def test_caption_lines_for_segments_drops_excised_gap_and_remaps():
    transcript = {
        "segments": [
            {
                "start": 10.0,
                "end": 13.0,
                "text": "cheese wheel",
                "words": [
                    {"start": 10.2, "end": 10.8, "word": "cheese"},
                    {"start": 10.9, "end": 11.5, "word": "wheel"},
                ],
            },
            {
                "start": 14.0,
                "end": 19.0,
                "text": "hey sky restart pc now",
                "words": [
                    {"start": 14.2, "end": 14.8, "word": "hey"},
                    {"start": 15.0, "end": 16.0, "word": "sky"},
                    {"start": 16.2, "end": 18.5, "word": "restart"},
                ],
            },
            {
                "start": 20.0,
                "end": 23.0,
                "text": "now scale it",
                "words": [
                    {"start": 20.5, "end": 21.0, "word": "now"},
                    {"start": 21.1, "end": 21.8, "word": "scale"},
                ],
            },
        ]
    }
    segments = [(10.0, 13.0), (20.0, 23.0)]
    lines = caption_lines_for_segments(transcript, segments)
    all_text = " ".join(line["text"] for line in lines)
    assert "cheese" in all_text
    assert "scale" in all_text
    assert "restart" not in all_text
    assert "sky" not in all_text
    # Segment 1 is 3.0s long; word "now" at source 20.5 maps to 3.0 + 0.5 = 3.5s
    seg2_line = [line for line in lines if "scale" in line["text"]][0]
    assert abs(seg2_line["start"] - 3.5) < 0.05


def test_remap_captions_for_segments_drops_gap_and_shifts():
    lines = [
        {"start": 10.5, "end": 11.5, "text": "before"},
        {"start": 14.0, "end": 17.0, "text": "tts donation"},
        {"start": 21.0, "end": 22.0, "text": "after"},
    ]
    remapped = remap_captions_for_segments(lines, [(10.0, 13.0), (20.0, 24.0)])
    assert [line["text"] for line in remapped] == ["before", "after"]
    assert remapped[0]["start"] == 0.5
    assert remapped[1]["start"] == 4.0


def test_finish_keep_supports_multi_segment_and_hook_title(tmp_path, monkeypatch):
    work = tmp_path / "work"
    output = tmp_path / "out"
    work.mkdir()
    output.mkdir()
    src = tmp_path / "span.mp4"
    _make_video(src, seconds=6.0)

    (work / "transcript.json").write_text(
        json.dumps({
            "segments": [
                {
                    "start": 10.0,
                    "end": 12.0,
                    "text": "part one",
                    "words": [
                        {"start": 10.2, "end": 10.8, "word": "part"},
                        {"start": 10.9, "end": 11.5, "word": "one"},
                    ],
                },
                {
                    "start": 12.2,
                    "end": 13.8,
                    "text": "hey sky restart",
                    "words": [
                        {"start": 12.3, "end": 13.7, "word": "restart"},
                    ],
                },
                {
                    "start": 14.0,
                    "end": 16.0,
                    "text": "part two",
                    "words": [
                        {"start": 14.2, "end": 14.8, "word": "part"},
                        {"start": 14.9, "end": 15.5, "word": "two"},
                    ],
                },
            ]
        }),
        encoding="utf-8",
    )

    def fake_cut_window(url, start, end, dest, work_dir, runner=None):
        dest = Path(dest)
        dest.write_bytes(src.read_bytes())
        return dest

    monkeypatch.setattr("tools.cut.cut_window_with_fallback", fake_cut_window)

    result = finish_keep(
        work,
        output,
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        1,
        None,
        None,
        "gameplay_crop",
        "",
        {
            "tiktok_caption": "xQc loses it prompting AI 😭 #xqc #ai #vibecoding",
            "youtube_title": "xQc Loses It Voice-Prompting AI 😭",
            "youtube_description": "xQc tries voice-prompting AI live on stream.\n#shorts #xqc #ai",
            "hashtags": "#xqc #ai #vibecoding #shorts",
            "why": "Excised mid-clip TTS troll interruption for one clean arc.",
            "youtube_title_alt": "Another angle",
            "pinned_comment": "Which side are you on?",
        },
        "AI RAGE",
        [],
        segments="10.0-12.0,14.0-16.0",
        hook_title="xQc tried voice-prompting AI and lost it 😭",
        hook_duration=2.0,
    )
    assert result["clip"].exists()
    assert result["cover"].exists()
    assert result["txt"].exists()
    info = probe_export(result["clip"])
    assert info["width"] == 1080
    assert info["height"] == 1920
    assert abs(info["duration"] - 4.0) < 0.3
    assert result["copy_warnings"] == []


def test_cut_segments_with_fallback_long_span_normalizes_mixed_streams(tmp_path, monkeypatch):
    part_a = tmp_path / "a.mp4"
    part_b = tmp_path / "b.mp4"
    subprocess.check_call(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=red:s=640x360:d=2:r=30",
            "-f", "lavfi", "-i", "sine=f=440:d=2:r=44100",
            "-shortest", str(part_a),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    subprocess.check_call(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=green:s=1280x720:d=2.5:r=60",
            "-f", "lavfi", "-i", "sine=f=880:d=2.5:r=48000",
            "-shortest", str(part_b),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    calls = []

    def fake_cut_window(url, start, end, dest, work_dir, runner=None):
        dest = Path(dest)
        calls.append((start, end))
        src = part_a if len(calls) == 1 else part_b
        dest.write_bytes(src.read_bytes())
        return dest

    monkeypatch.setattr("tools.cut.cut_window_with_fallback", fake_cut_window)

    dest = tmp_path / "long_stitched.mp4"
    # Span is 500s (> 300s), forcing the per-segment download + _concat_segment_files branch
    cut_segments_with_fallback(
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        [(10.0, 12.0), (508.0, 510.5)],
        dest,
        tmp_path / "work",
    )
    assert len(calls) == 2
    info = probe_export(dest)
    assert info["width"] == 640
    assert info["height"] == 360
    assert abs(info["duration"] - 4.5) < 0.3


def test_join_keeps_the_frame_rate(tmp_path):
    from tools.cut import _frame_rate, concat_segments

    source = tmp_path / "source.mp4"
    subprocess.check_call([
        "ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=320x180:d=6:r=60",
        "-f", "lavfi", "-i", "sine=d=6", "-shortest", str(source),
    ])
    joined = concat_segments(source, [(0.0, 2.0), (3.0, 5.0)], tmp_path / "joined.mp4")
    assert _frame_rate(joined) == "60/1"
