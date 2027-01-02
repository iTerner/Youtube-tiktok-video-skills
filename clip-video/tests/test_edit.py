import subprocess

from tools.layout import choose_layout
from tools.edit import export_vertical, probe_export
from tools.cover import write_cover


def make_landscape(path, seconds=62):
    subprocess.check_call([
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", f"color=c=blue:s=1280x720:d={seconds}:r=30",
        "-f", "lavfi", "-i", f"sine=f=440:d={seconds}",
        "-shortest", str(path)
    ])


def test_layout_choice_depends_on_source():
    assert choose_layout("gaming", True) == "gameplay_stack"
    assert choose_layout("gaming", False) == "gameplay_crop"
    assert choose_layout("irl", False) == "irl_fill"
    assert choose_layout("just_chatting", True) == "chat_face"
    assert choose_layout("edited", False) == "edited_fill"


def test_export_is_1080x1920_60fps(tmp_path):
    src = tmp_path / "src.mp4"
    dest = tmp_path / "clip_01.mp4"
    make_landscape(src, 62)
    export_vertical(src, dest, "gameplay_crop", "Kai Cenat Failed The Train", [])
    info = probe_export(dest)
    assert info["width"] == 1080
    assert info["height"] == 1920
    assert abs(info["fps"] - 60) < 0.1
    assert 61 <= info["duration"] <= 75


def _pixel(path, x, y):
    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(path),
        "-vf", f"crop=2:2:{x}:{y},scale=1:1",
        "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
    ])
    return tuple(raw[:3])


def test_gameplay_stack_puts_reaction_over_gameplay(tmp_path, corner_plan):
    src = tmp_path / "src.mp4"
    dest = tmp_path / "clip_stack_look.mp4"
    subprocess.check_call([
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", "color=c=blue:s=1280x720:d=2:r=30",
        "-f", "lavfi", "-i", "color=c=lime:s=320x240:d=2:r=30",
        "-f", "lavfi", "-i", "sine=f=440:d=2",
        "-filter_complex", "[0][1]overlay=0:0",
        "-shortest", str(src),
    ])
    export_vertical(
        src,
        dest,
        "gameplay_stack",
        "Kai Cenat Failed The Train",
        [],
        plan=corner_plan,
    )
    top = _pixel(dest, 540, 400)
    seam_top = _pixel(dest, 540, 700)
    seam = _pixel(dest, 540, 768)
    seam_bot = _pixel(dest, 540, 860)
    bottom = _pixel(dest, 540, 1400)
    assert top[1] > top[2] + 40
    assert seam_top[1] > seam_top[2] + 40
    assert seam[0] < 40 and seam[1] < 40 and seam[2] < 40
    assert seam_bot[2] > seam_bot[1] + 40
    assert bottom[2] > bottom[1] + 40


def _frame_rgb(dest, tmp_path, name, seconds):
    frame = tmp_path / name
    subprocess.check_call([
        "ffmpeg", "-y", "-v", "error", "-ss", str(seconds), "-i", str(dest),
        "-frames:v", "1", str(frame),
    ])
    return subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(frame),
        "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
    ])


def test_title_underline_is_centered(tmp_path):
    src = tmp_path / "src.mp4"
    dest = tmp_path / "clip_underline.mp4"
    make_landscape(src, 2)
    export_vertical(src, dest, "gameplay_crop", "Kai Cenat Failed The Train", [])
    raw = _frame_rgb(dest, tmp_path, "underline.jpg", 0.4)
    width = 1080
    amber_x = []
    for y in range(80, 180):
        row = y * width * 3
        for x in range(width):
            i = row + x * 3
            r, g, b = raw[i], raw[i + 1], raw[i + 2]
            if r > 180 and 120 < g < 210 and b < 90:
                amber_x.append(x)
    assert amber_x
    assert min(amber_x) > 200
    assert abs((min(amber_x) + max(amber_x)) / 2 - 540) < 30


def test_stack_captions_clear_the_seam(tmp_path, corner_plan):
    src = tmp_path / "src.mp4"
    dest = tmp_path / "clip_seam_caption.mp4"
    subprocess.check_call([
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", "color=c=blue:s=1280x720:d=2:r=30",
        "-f", "lavfi", "-i", "color=c=lime:s=320x240:d=2:r=30",
        "-f", "lavfi", "-i", "sine=f=440:d=2",
        "-filter_complex", "[0][1]overlay=0:0",
        "-shortest", str(src),
    ])
    export_vertical(
        src,
        dest,
        "gameplay_stack",
        "Kai Cenat Failed The Train",
        [{
            "start": 0.3,
            "end": 1.2,
            "text": "ledge",
            "words": [{"start": 0.3, "end": 1.2, "word": "ledge"}],
        }],
        plan=corner_plan,
    )
    raw = _frame_rgb(dest, tmp_path, "seam_caption.jpg", 0.6)
    width = 1080
    ink_y = []
    for y in range(640, 820):
        row = y * width * 3
        for x in range(width):
            i = row + x * 3
            r, g, b = raw[i], raw[i + 1], raw[i + 2]
            if 764 <= y <= 772:
                continue
            if r < 40 and g < 40 and b < 40:
                ink_y.append(y)
    assert ink_y
    assert max(ink_y) < 760


def test_gameplay_stack_without_facecam_does_not_duplicate_halves(tmp_path):
    src = tmp_path / "src.mp4"
    dest = tmp_path / "clip_stack_fallback.mp4"
    make_landscape(src, 2)
    export_vertical(src, dest, "gameplay_stack", "Kai Cenat Failed The Train", [])
    info = probe_export(dest)
    assert info["width"] == 1080
    assert info["height"] == 1920
    top = _pixel(dest, 540, 400)
    bottom = _pixel(dest, 540, 1400)
    assert top[2] > 150
    assert bottom[2] > 150


def test_gameplay_stack_export_is_1080x1920(tmp_path, corner_plan):
    src = tmp_path / "src.mp4"
    dest = tmp_path / "clip_stack.mp4"
    make_landscape(src, 2)
    export_vertical(
        src,
        dest,
        "gameplay_stack",
        "Kai Cenat Failed The Train",
        [],
        plan=corner_plan,
    )
    info = probe_export(dest)
    assert info["width"] == 1080
    assert info["height"] == 1920
    assert abs(info["fps"] - 60) < 0.1


def test_irl_fill_export_is_1080x1920(tmp_path):
    src = tmp_path / "src.mp4"
    dest = tmp_path / "clip_irl.mp4"
    make_landscape(src, 2)
    export_vertical(
        src,
        dest,
        "irl_fill",
        "Kai Cenat Found A Stranger",
        [],
        facecam={"x": 0.10, "y": 0.20, "w": 0.22, "h": 0.40},
        keep_chat=False,
    )
    info = probe_export(dest)
    assert info["width"] == 1080
    assert info["height"] == 1920
    assert abs(info["fps"] - 60) < 0.1


def test_chat_face_export_is_1080x1920(tmp_path):
    src = tmp_path / "src.mp4"
    dest = tmp_path / "clip_face.mp4"
    make_landscape(src, 2)
    export_vertical(
        src,
        dest,
        "chat_face",
        "Kai Cenat Failed The Train",
        [],
        facecam={"x": 0.35, "y": 0.15, "w": 0.30, "h": 0.50},
        keep_chat=True,
    )
    info = probe_export(dest)
    assert info["width"] == 1080
    assert info["height"] == 1920
    assert abs(info["fps"] - 60) < 0.1


def test_spoken_word_highlight_covers_the_letters(tmp_path):
    src = tmp_path / "src.mp4"
    dest = tmp_path / "clip_highlight.mp4"
    frame = tmp_path / "highlight.jpg"
    make_landscape(src, 2)
    export_vertical(
        src,
        dest,
        "gameplay_crop",
        "Kai Cenat Failed The Train",
        [{
            "start": 0.2,
            "end": 1.2,
            "text": "There's a ledge",
            "words": [
                {"start": 0.2, "end": 0.5, "word": "There's"},
                {"start": 0.5, "end": 0.7, "word": "a"},
                {"start": 0.7, "end": 1.2, "word": "ledge"},
            ],
        }],
    )
    subprocess.check_call([
        "ffmpeg", "-y", "-v", "error", "-ss", "0.9", "-i", str(dest),
        "-frames:v", "1", str(frame),
    ])
    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(frame),
        "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
    ])
    width, height = 1080, 1920
    amber = []
    ink = []
    for y in range(1200, 1360):
        row = y * width * 3
        for x in range(width):
            i = row + x * 3
            r, g, b = raw[i], raw[i + 1], raw[i + 2]
            if r > 180 and 120 < g < 210 and b < 90:
                amber.append((x, y))
            if r < 40 and g < 40 and b < 40:
                ink.append((x, y))
    assert amber
    amber_left = min(x for x, _ in amber)
    amber_right = max(x for x, _ in amber)
    amber_top = min(y for _, y in amber)
    amber_bot = max(y for _, y in amber)
    band = [(x, y) for x, y in ink if amber_top - 8 <= y <= amber_bot + 8]
    assert band
    rightmost = max(band, key=lambda point: point[0])
    assert amber_left + 8 <= rightmost[0] <= amber_right - 8
    ink_in_bar = [
        (x, y) for x, y in band
        if amber_left + 6 <= x <= amber_right - 6 and amber_top + 4 <= y <= amber_bot - 4
    ]
    assert len(ink_in_bar) > 40


def test_export_keeps_apostrophe_captions(tmp_path):
    src = tmp_path / "src.mp4"
    dest = tmp_path / "clip_apos.mp4"
    make_landscape(src, 2)
    export_vertical(
        src,
        dest,
        "gameplay_crop",
        "Kai Cenat Failed The Train",
        [{"start": 0.2, "end": 1.0, "text": "There's a ledge"}],
    )
    assert dest.exists()
    assert dest.stat().st_size > 1000


def test_cover_is_jpeg(tmp_path):
    frame = tmp_path / "frame.jpg"
    subprocess.check_call([
        "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=red:s=640x360", "-frames:v", "1", str(frame)
    ])
    cover = write_cover(frame, tmp_path / "clip_01.jpg", "NO WAY")
    assert cover.exists()
    assert cover.suffix == ".jpg"




def test_export_vertical_renders_source_credit_when_provided(tmp_path):
    src = tmp_path / "src.mp4"
    dest_plain = tmp_path / "clip_plain.mp4"
    dest_credit = tmp_path / "clip_credit.mp4"
    make_landscape(src, 2)
    export_vertical(src, dest_plain, "gameplay_crop", "Kai Cenat Failed The Train", [])
    export_vertical(
        src,
        dest_credit,
        "gameplay_crop",
        "Kai Cenat Failed The Train",
        [],
        source_credit="TWITCH.TV/XQC",
    )
    raw_plain = _frame_rgb(dest_plain, tmp_path, "plain.jpg", 0.4)
    raw_credit = _frame_rgb(dest_credit, tmp_path, "credit.jpg", 0.4)
    width = 1080
    diff_pixels = 0
    for y in range(140, 240):
        row = y * width * 3
        for x in range(250, 830):
            i = row + x * 3
            if (
                abs(raw_credit[i] - raw_plain[i]) > 35
                or abs(raw_credit[i + 1] - raw_plain[i + 1]) > 35
                or abs(raw_credit[i + 2] - raw_plain[i + 2]) > 35
            ):
                diff_pixels += 1
    assert diff_pixels > 80


def test_quiet_source_is_exported_at_platform_loudness(tmp_path):
    src, dest = tmp_path / "quiet.mp4", tmp_path / "clip.mp4"
    subprocess.check_call([
        "ffmpeg", "-v", "error", "-y",
        "-f", "lavfi", "-i", "color=c=blue:s=640x360:d=6:r=30",
        "-f", "lavfi", "-i", "sine=f=440:d=6,volume=-30dB",
        "-shortest", str(src),
    ])
    export_vertical(src, dest, "gameplay_crop", "", [])
    log = subprocess.run(
        ["ffmpeg", "-i", str(dest), "-vn", "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True
    ).stderr
    loudness = float(log.rsplit("I:", 1)[1].split("LUFS")[0])
    assert -16.5 < loudness < -12


def test_export_works_in_a_folder_with_special_letters(tmp_path):
    folder = tmp_path / "גיא's clips, 100% [new]"
    folder.mkdir()
    src, dest = folder / "src.mp4", folder / "clip_01.mp4"
    make_landscape(src, 2)
    line = {"start": 0.2, "end": 1.2, "text": "LOCK IN"}
    export_vertical(
        src, dest, "gameplay_crop", "It's 100% done", [line], source_credit="YOUTUBE.COM/@XQC", hook_title="he did *it* 😭"
    )
    assert probe_export(dest)["height"] == 1920
    assert sorted(p.name for p in folder.iterdir()) == ["clip_01.mp4", "src.mp4"]
