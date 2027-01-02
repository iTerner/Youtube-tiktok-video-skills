import subprocess
from pathlib import Path

import pytest
from PIL import Image

from tools.edit import export_vertical, probe_export
from tools.hook_card import render_hook_card, split_emoji_runs


def _frame_rgb(dest: Path, tmp_path: Path, name: str, seconds: float) -> bytes:
    frame = tmp_path / name
    subprocess.check_call(
        [
            "ffmpeg", "-y", "-v", "error", "-ss", str(seconds), "-i", str(dest),
            "-frames:v", "1", str(frame),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return subprocess.check_output(
        [
            "ffmpeg", "-v", "error", "-i", str(frame),
            "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
        ]
    )


def _count_white_pixels(raw: bytes, y_start: int, y_end: int, width: int = 1080) -> int:
    count = 0
    for y in range(y_start, y_end):
        row = y * width * 3
        for x in range(100, width - 100):
            i = row + x * 3
            if raw[i] > 235 and raw[i + 1] > 235 and raw[i + 2] > 235:
                count += 1
    return count


def test_split_emoji_runs_handles_mixed_text_and_emojis():
    runs = split_emoji_runs("xQc lost it 😭🔥 right now")
    assert runs == [("xQc lost it ", False), ("😭🔥", True), (" right now", False)]


def test_render_hook_card_produces_white_pill_with_color_emoji(tmp_path):
    out = tmp_path / "hook.png"
    path, w, h = render_hook_card("xQc tried voice-prompting AI and lost it 😭🔥", out)
    assert path.exists()
    assert 240 <= w <= 944
    assert h > 80

    img = Image.open(path).convert("RGBA")
    colorful = 0
    white = 0
    for r, g, b, a in img.getdata():
        if a < 50:
            continue
        if r > 240 and g > 240 and b > 240:
            white += 1
        elif abs(r - g) > 35 or abs(g - b) > 35:
            colorful += 1
    assert white > 5000
    assert colorful > 100  # proves native color emoji glyphs rendered

    with pytest.raises(ValueError):
        render_hook_card("   ", tmp_path / "empty.png")


def test_export_vertical_hook_title_visible_then_disappears(tmp_path):
    src = tmp_path / "src.mp4"
    dest = tmp_path / "clip_hook.mp4"
    subprocess.check_call(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=navy:s=1280x720:d=4:r=30",
            "-f", "lavfi", "-i", "sine=f=440:d=4",
            "-shortest", str(src),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    export_vertical(
        src,
        dest,
        "gameplay_crop",
        "",
        [{"start": 0.2, "end": 1.5, "text": "NO WAY"}],
        hook_title="xQc really told Claude to lock in 😤",
        hook_duration=2.0,
    )
    info = probe_export(dest)
    assert info["width"] == 1080
    assert info["height"] == 1920

    raw_early = _frame_rgb(dest, tmp_path, "early.jpg", 0.5)
    raw_late = _frame_rgb(dest, tmp_path, "late.jpg", 2.8)
    # Hook card now sits in the upper-middle eye-line (y ~ 360..640)
    assert _count_white_pixels(raw_early, 340, 660) > 20000
    assert _count_white_pixels(raw_late, 340, 660) < 500


def test_export_vertical_hook_title_works_on_gameplay_stack(tmp_path, corner_plan):
    src = tmp_path / "stack_src.mp4"
    dest = tmp_path / "clip_stack_hook.mp4"
    subprocess.check_call(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=navy:s=1280x720:d=3.5:r=30",
            "-f", "lavfi", "-i", "color=c=darkgreen:s=320x240:d=3.5:r=30",
            "-f", "lavfi", "-i", "sine=f=440:d=3.5",
            "-filter_complex", "[0][1]overlay=0:0",
            "-shortest", str(src),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    export_vertical(
        src,
        dest,
        "gameplay_stack",
        "",
        [{"start": 0.2, "end": 1.2, "text": "LOCK IN"}],
        plan=corner_plan,
        source_credit="YOUTUBE.COM/@XQC",
        hook_title="xQc started vibe coding with two PCs 😭",
        hook_duration=1.8,
    )
    raw_early = _frame_rgb(dest, tmp_path, "stack_early.jpg", 0.5)
    raw_late = _frame_rgb(dest, tmp_path, "stack_late.jpg", 2.5)
    # Hook card sits in the eye-line just above the captions & split seam (y ~ 360..640)
    assert _count_white_pixels(raw_early, 360, 645) > 15000
    assert _count_white_pixels(raw_late, 360, 645) < 500


def test_stars_around_two_words_emphasize_both(tmp_path):
    pair, single = tmp_path / "pair.png", tmp_path / "single.png"
    render_hook_card("he gave it *full access* now", pair)
    render_hook_card("he gave it *full* *access* now", single)
    assert pair.read_bytes() == single.read_bytes()


def test_render_hook_card_wraps_oversized_unbreakable_token_inside_card(tmp_path):
    out = tmp_path / "long_token.png"
    path, w, h = render_hook_card(
        "SUPERLONGUNBREAKABLEWORDTHATEXCEEDS920PIXELSWITHNOWHITESPACEATALL 😭",
        out,
    )
    assert path.exists()
    assert w <= 944
    img = Image.open(path).convert("RGBA")
    # Ensure left and right outer margins of the card remain clean (no dark ink clipped at edges)
    dark_edge_pixels = 0
    for y in range(16, h - 16):
        for x in (*range(4, 12), *range(w - 12, w - 4)):
            r, g, b, a = img.getpixel((x, y))
            if a > 200 and r < 80 and g < 80 and b < 80:
                dark_edge_pixels += 1
    assert dark_edge_pixels == 0


def test_export_vertical_both_title_and_hook_title_on_gameplay_stack(tmp_path, corner_plan):
    src = tmp_path / "both_src.mp4"
    dest = tmp_path / "both_out.mp4"
    subprocess.check_call(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=navy:s=1280x720:d=3.0:r=30",
            "-f", "lavfi", "-i", "color=c=darkgreen:s=320x240:d=3.0:r=30",
            "-f", "lavfi", "-i", "sine=f=440:d=3.0",
            "-filter_complex", "[0][1]overlay=0:0",
            "-shortest", str(src),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    export_vertical(
        src,
        dest,
        "gameplay_stack",
        "VOICE CODING",
        [{"start": 0.2, "end": 1.2, "text": "CHEESE WHEEL"}],
        plan=corner_plan,
        source_credit="YOUTUBE.COM/@XQC",
        hook_title="xQc tried voice-prompting AI and lost it 😭",
        hook_duration=1.5,
    )
    raw_early = _frame_rgb(dest, tmp_path, "both_early.jpg", 0.5)
    raw_late = _frame_rgb(dest, tmp_path, "both_late.jpg", 2.2)
    assert _count_white_pixels(raw_early, 340, 645) > 15000
    assert _count_white_pixels(raw_late, 340, 645) < 500
