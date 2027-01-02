import subprocess

import cv2
import numpy as np
import pytest

from tools.edit import export_clean_frame, export_vertical, probe_export, resolve_layout
from tools.framing import FULL_CAMERA, FULL_SCREEN, SPLIT, FramingPlan, Segment, build_plan
from tools.framing import camera as camera_module
from tools.framing.camera import find_cameras
from tools.framing.geometry import CAMERA_ASPECT, SCREEN_ASPECT, Rect
from tools.framing.media import Shot, find_cuts
from tools.framing.screen import choose_screen
from tools.layout import choose_layout

W, H = 960, 540
CAMERA = Rect(0, 0, 220, 172)
FACE = Rect(90, 50, 50, 66)
rng = np.random.default_rng(7)
ROOM = cv2.resize(rng.integers(40, 220, (9, 12, 3), dtype=np.uint8), (220, 172), interpolation=cv2.INTER_CUBIC)


def screen_picture(chat: bool = True, seed: int = 0) -> np.ndarray:
    """A stream picture: dark screen, camera at the top left, chat text below it."""
    noise = np.random.default_rng(seed)
    picture = np.full((H, W, 3), 24, np.uint8)
    picture[:172, :220] = ROOM
    if chat:
        for y in range(180, 330, 20):
            picture[y:y + 9, 4:216] = noise.integers(60, 255, (9, 212, 1), dtype=np.uint8)
    return picture


def punch_in(picture: np.ndarray, scale: float) -> np.ndarray:
    return cv2.resize(picture, None, fx=scale, fy=scale)[:H, :W]


def shot(picture_of, start=0.0, end=5.0) -> Shot:
    return Shot(start, end, [picture_of(i) for i in range(8)])


@pytest.fixture
def faces(monkeypatch):
    """Set the faces of each shot by its start time."""
    table: dict[float, list[Rect]] = {}
    monkeypatch.setattr(camera_module, "_detect_faces", lambda s: [table.get(s.start, [])] * len(s.frames))
    return table


def assert_near(rect: Rect, expected: Rect, tolerance: float = 4):
    for side in ("x", "y", "right", "bottom"):
        assert abs(getattr(rect, side) - getattr(expected, side)) <= tolerance, (rect, expected)


# --- cuts


def noise_frames(count: int, level: int) -> np.ndarray:
    return np.random.default_rng(1).integers(100 - level, 101 + level, (count, 54, 96), dtype=np.uint8)


def test_cut_is_a_single_jump_not_fast_motion():
    frames = noise_frames(300, 1)
    frames[101:] += 60
    frames[200:260] = noise_frames(60, 90)
    cuts = [time for time, _ in find_cuts(frames, 60)]
    assert cuts[0] == pytest.approx(100.75 / 60)
    assert not [t for t in cuts if 202 / 60 < t < 258 / 60]


def test_cut_in_the_calm_webcam_area_shows_during_fast_game_motion():
    frames = noise_frames(200, 90)
    frames[:, :18, :32] = 40
    frames[120:, :18, :32] = 90
    assert [time for time, _ in find_cuts(frames, 60)] == [pytest.approx(119.75 / 60)]


def test_a_short_shot_joins_the_zoom_and_not_the_picture_before_it():
    from tools.framing.media import _absorb_unsampled

    before, short, zoom = Shot(0, 58.16, ["a"]), Shot(58.16, 58.61, []), Shot(58.61, 61.7, ["b"])
    joined = _absorb_unsampled([before, short, zoom], [22.9, 4.8])
    assert [(shot.start, shot.end) for shot in joined] == [(0, 58.16), (58.16, 61.7)]


# --- camera


def test_camera_border_is_exact_and_chat_below_is_outside(faces):
    faces[0.0] = [FACE]
    view, = find_cameras([shot(lambda i: screen_picture(seed=i))])
    assert_near(view.rect, CAMERA)


@pytest.mark.parametrize("flip", [None, 0, 1, -1])
def test_camera_is_found_in_every_corner(faces, flip):
    def turned(rect):
        x = W - rect.right if flip in (1, -1) else rect.x
        y = H - rect.bottom if flip in (0, -1) else rect.y
        return Rect(x, y, rect.w, rect.h)

    faces[0.0] = [turned(FACE)]
    picture = screen_picture(chat=False)
    view, = find_cameras([shot(lambda i: picture if flip is None else cv2.flip(picture, flip))])
    assert_near(view.rect, turned(CAMERA))


def test_camera_away_from_the_picture_edge_is_found(faces):
    faces[0.0] = [Rect(FACE.x + 300, FACE.y + 200, FACE.w, FACE.h)]
    picture = np.full((H, W, 3), 24, np.uint8)
    picture[200:372, 300:520] = ROOM
    view, = find_cameras([shot(lambda i: picture)])
    assert_near(view.rect, Rect(300, 200, 220, 172))


@pytest.mark.parametrize("zoomed_until", [8.0, 30.0])
def test_punch_in_scales_the_camera(faces, zoomed_until):
    faces[0.0] = [FACE]
    faces[5.0] = [FACE.scaled(1.7, 1.7)]
    normal, zoomed = find_cameras([
        shot(lambda i: screen_picture(seed=i)),
        shot(lambda i: punch_in(screen_picture(seed=i), 1.7), 5.0, zoomed_until),
    ])
    assert_near(normal.rect, CAMERA)
    assert_near(zoomed.rect, CAMERA.scaled(1.7, 1.7), 8)


def test_punch_in_holds_while_a_hand_hides_the_face(faces):
    faces[0.0] = [FACE]
    faces[5.0] = [FACE.scaled(1.7, 1.7)]
    covered = punch_in(screen_picture(), 1.7)
    covered[60:290, 60:330] = 150
    shots = [
        shot(lambda i: screen_picture(seed=i)),
        shot(lambda i: punch_in(screen_picture(seed=i), 1.7), 5.0, 8.0),
        shot(lambda i: covered, 8.0, 9.0),
    ]
    _, zoomed, hidden = find_cameras(shots)
    assert_near(hidden.rect, zoomed.rect)


def test_punch_in_is_found_while_hands_make_the_face_small(faces):
    faces[0.0] = [FACE]
    faces[5.0] = [Rect(FACE.x * 1.7, FACE.y * 1.7, FACE.w, FACE.h * 0.9)]
    shots = [
        shot(lambda i: screen_picture(seed=i)),
        shot(lambda i: punch_in(screen_picture(seed=i), 1.7), 5.0, 6.0),
    ]
    _, view = find_cameras(shots)
    assert_near(view.rect, CAMERA.scaled(1.7, 1.7), 8)


def test_dark_punch_in_with_weak_borders_is_found_by_the_room(faces):
    faces[0.0] = [FACE]
    faces[5.0] = [FACE.scaled(1.7, 1.7)]
    zoomed = punch_in(screen_picture(chat=False), 1.7)
    zoomed[:180, 372:376] = zoomed[:180, 368:372]
    zoomed[:180, 376:380] = zoomed[:180, 368:372]
    shots = [shot(lambda i: screen_picture(seed=i)), shot(lambda i: zoomed, 5.0, 6.0)]
    _, view = find_cameras(shots)
    assert_near(view.rect, CAMERA.scaled(1.7, 1.7), 12)


def test_hidden_border_uses_a_place_that_another_shot_proves(faces):
    faces[0.0] = [FACE]
    faces[5.0] = [FACE.scaled(1.7, 1.7)]
    faces[7.0] = [Rect(560, 200, 130, 170)]
    faded = cv2.GaussianBlur(punch_in(screen_picture(chat=False), 1.7), (61, 61), 0)
    shots = [
        shot(lambda i: screen_picture(seed=i)),
        shot(lambda i: punch_in(screen_picture(seed=i), 1.7), 5.0, 7.0),
        shot(lambda i: faded, 7.0, 8.0),
    ]
    _, zoomed, hidden = find_cameras(shots)
    assert hidden.rect == zoomed.rect


def test_large_game_face_does_not_replace_the_streamer(faces):
    npc = Rect(600, 200, 150, 200)
    faces[0.0] = [FACE]
    faces[5.0] = [npc, FACE]
    # The game picture hides the camera border: only the room is the same.
    faded = cv2.GaussianBlur(screen_picture(chat=False), (31, 31), 0)
    _, view = find_cameras([shot(lambda i: screen_picture(seed=i)), shot(lambda i: faded, 5.0, 10.0)])
    assert_near(view.rect, CAMERA)


def test_full_frame_camera_and_missing_camera(faces):
    faces[0.0] = [FACE]
    faces[5.0] = [Rect(430, 140, 110, 150)]
    blank = np.full((H, W, 3), 90, np.uint8)
    shots = [
        shot(lambda i: screen_picture(seed=i)),
        shot(lambda i: blank, 5.0, 10.0),
        shot(lambda i: blank, 10.0, 20.0),
    ]
    _, full, missing = find_cameras(shots)
    assert full.rect is None and full.face is not None
    assert missing is None


# --- screen


def test_screen_shows_full_height_clear_of_the_camera():
    picture = np.tile(rng.integers(0, 255, (H, W, 1), dtype=np.uint8), (1, 1, 3))
    crop = choose_screen([picture] * 3, CAMERA)
    assert crop.h == H
    assert crop.w / crop.h == pytest.approx(SCREEN_ASPECT)
    assert crop.x >= CAMERA.right
    assert crop.cx == pytest.approx(W / 2, abs=12)


def test_screen_moves_to_content_that_is_not_in_the_center():
    picture = np.full((H, W, 3), 24, np.uint8)
    picture[60:480, 700:940] = rng.integers(0, 255, (420, 240, 1), dtype=np.uint8)
    crop = choose_screen([picture] * 3, CAMERA)
    assert crop.x <= 700 and crop.right >= 930


# --- plan and render


def encode(path, frames, fps=30):
    process = subprocess.Popen(
        [
            "ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(fps),
            "-i", "-", "-c:v", "libx264", "-preset", "ultrafast", "-qp", "8", "-pix_fmt", "yuv420p", str(path),
        ],
        stdin=subprocess.PIPE,
    )
    for frame in frames:
        process.stdin.write(frame.tobytes())
    process.stdin.close()
    assert process.wait() == 0


def test_plan_follows_a_punch_in_and_keeps_the_top_framing(tmp_path, monkeypatch):
    def faces(s):
        zoomed = s.start > 1
        return [[FACE.scaled(1.7, 1.7) if zoomed else FACE]] * len(s.frames)

    monkeypatch.setattr(camera_module, "_detect_faces", faces)
    source = tmp_path / "source.mp4"
    encode(source, [screen_picture(seed=i // 10) for i in range(60)]
           + [punch_in(screen_picture(seed=i // 10), 1.7) for i in range(60)])
    plan = build_plan(source)
    assert [s.mode for s in plan.segments] == [SPLIT, SPLIT]
    normal, zoomed = plan.segments
    assert 59 / 30 < normal.end < 2.0
    for segment, scale in ((normal, 1), (zoomed, 1.7)):
        assert segment.camera.right <= 220 * scale and segment.camera.bottom <= 172 * scale + 2
        assert segment.camera.w / segment.camera.h == pytest.approx(CAMERA_ASPECT, rel=0.03)
        assert segment.screen.x >= 218 * scale
    assert zoomed.camera.w / normal.camera.w == pytest.approx(1.7, rel=0.03)


def test_export_switches_modes_on_the_exact_frame_and_cover_matches(tmp_path):
    red, blue = np.zeros((H, W, 3), np.uint8), np.zeros((H, W, 3), np.uint8)
    red[..., 2], blue[..., 0] = 200, 200
    source, video, cover = tmp_path / "s.mp4", tmp_path / "out.mp4", tmp_path / "cover.png"
    encode(source, [red] * 30 + [blue] * 30)
    plan = FramingPlan((
        Segment(0, 29.75 / 30, SPLIT, Rect(0, 0, 220, 156), Rect(224, 0, 506, 540)),
        Segment(29.75 / 30, 2, FULL_CAMERA, camera=Rect(300, 0, 302, 540)),
    ))
    export_vertical(source, video, "gameplay_stack", "", [], plan=plan)
    info = probe_export(video)
    assert (info["width"], info["height"], info["fps"]) == (1080, 1920, 60)
    cap = cv2.VideoCapture(str(video))
    frames = [cap.read()[1] for _ in range(int(cap.get(cv2.CAP_PROP_FRAME_COUNT)))]
    assert len(frames) == 120
    assert all(f[400, 540, 2] > 150 and f[768].max() < 40 for f in frames[:60])
    assert all(f[400, 540, 0] > 150 and f[768, :, 0].min() > 150 for f in frames[60:])
    export_clean_frame(source, cover, "gameplay_stack", 0.5, plan=plan)
    assert np.abs(cv2.imread(str(cover)).astype(int) - frames[30]).mean() < 4


def test_stack_without_a_camera_becomes_a_full_picture(tmp_path, capsys):
    source = tmp_path / "blank.mp4"
    encode(source, [np.full((H, W, 3), 40, np.uint8)] * 30)
    assert [s.mode for s in build_plan(source).segments] == [FULL_SCREEN]
    assert resolve_layout(source, "gameplay_stack") == ("gameplay_crop", None)
    assert "no facecam" in capsys.readouterr().err


def test_screen_streams_with_a_camera_use_the_stack():
    assert choose_layout("edited", True) == "gameplay_stack"
    assert choose_layout("edited", False) == "edited_fill"
