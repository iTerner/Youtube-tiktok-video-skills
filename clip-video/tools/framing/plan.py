"""Turn a clip into a list of segments. Each segment has fixed crops."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tools.framing.camera import CameraView, find_cameras
from tools.framing.geometry import CAMERA_ASPECT, OUTPUT_ASPECT, Rect, largest_inside
from tools.framing.media import Clip, load_clip
from tools.framing.screen import choose_screen

SPLIT = "split_stack"
FULL_CAMERA = "fullscreen_face"
FULL_SCREEN = "fullscreen_screen"

# Keep a few pixels away from the camera border (sample-frame pixels).
CAMERA_INSET = 3
# The face takes at least this share of the camera panel height.
MIN_FACE_SHARE = 0.36
FACE_LINE = 0.46
# Smaller moves of a crop are noise: keep the crop of the shot before.
DEADBAND = 0.04
# A shorter shot is over before a viewer can use a new screen position.
MIN_SCREEN_MOVE_S = 1.5


@dataclass(frozen=True)
class Segment:
    """Crops are source pixels. ``camera`` is the top panel, ``screen`` the bottom one.

    A full-frame mode has only the crop that it shows.
    """

    start: float
    end: float
    mode: str
    camera: Rect | None = None
    screen: Rect | None = None

    @property
    def crops(self) -> tuple:
        return self.mode, self.camera, self.screen


@dataclass(frozen=True)
class FramingPlan:
    segments: tuple[Segment, ...]

    @property
    def is_split(self) -> bool:
        return any(s.mode == SPLIT for s in self.segments)

    def at(self, t: float) -> Segment:
        return next((s for s in self.segments if t < s.end), self.segments[-1])


def build_plan(path: Path) -> FramingPlan:
    clip = load_clip(Path(path))
    return FramingPlan(tuple(_merge(_segments(clip, find_cameras(clip.shots)))))


def _camera_window(views: list[CameraView | None]) -> Rect:
    """The top-panel crop as fractions of the camera rectangle.

    One window for the whole clip: the top panel then keeps the same framing
    through cuts and punch-ins.
    """
    pairs = [(v.rect.inset(CAMERA_INSET), v.face) for v in views if v and v.rect and v.face]
    if not pairs:
        return Rect(0, 0, 1, 1)
    aspect = float(np.median([rect.w / rect.h for rect, _ in pairs]))
    face_h = float(np.median([face.h / rect.h for rect, face in pairs]))
    face_x = float(np.median([(face.cx - rect.x) / rect.w for rect, face in pairs]))
    face_y = float(np.median([(face.cy - rect.y) / rect.h for rect, face in pairs]))
    # Work in units of the camera height, so both axes have the same scale.
    whole = Rect(0, 0, aspect, 1)
    window = largest_inside(whole, CAMERA_ASPECT, face_x * aspect, face_y)
    height = min(window.h, max(face_h / MIN_FACE_SHARE, 0.4))
    width = height * CAMERA_ASPECT
    x = min(max(face_x * aspect - width / 2, 0), aspect - width)
    y = min(max(face_y - FACE_LINE * height, 0), 1 - height)
    return Rect(x / aspect, y, width / aspect, height)


def _segments(clip: Clip, views: list[CameraView | None]) -> list[Segment]:
    sample_h, sample_w = clip.shots[0].frames[0].shape[:2]
    to_source = lambda rect: rect.scaled(clip.width / sample_w, clip.height / sample_h).even()
    frame = Rect(0, 0, sample_w, sample_h)
    window = _camera_window(views)

    segments: list[Segment] = []
    last_view: CameraView | None = None
    screen = face_crop = None
    for shot, view in zip(clip.shots, views):
        if view is None:
            crop = largest_inside(frame, OUTPUT_ASPECT, frame.cx, frame.cy)
            segments.append(Segment(shot.start, shot.end, FULL_SCREEN, screen=to_source(crop)))
        elif view.rect is None:
            crop = largest_inside(frame, OUTPUT_ASPECT, view.face.cx, view.face.cy)
            face_crop = _steady(face_crop, crop, frame)
            segments.append(Segment(shot.start, shot.end, FULL_CAMERA, camera=to_source(face_crop)))
        else:
            inner = view.rect.inset(CAMERA_INSET)
            camera = Rect(
                inner.x + window.x * inner.w, inner.y + window.y * inner.h, window.w * inner.w, window.h * inner.h
            )
            same_camera = last_view and last_view.rect and last_view.rect.iou(view.rect) > 0.9
            if not same_camera:
                screen = choose_screen(shot.frames, view.rect.inset(-CAMERA_INSET))
            elif shot.duration >= MIN_SCREEN_MOVE_S:
                screen = _steady(screen, choose_screen(shot.frames, view.rect.inset(-CAMERA_INSET)), frame)
            segments.append(Segment(shot.start, shot.end, SPLIT, to_source(camera), to_source(screen)))
        last_view = view
    return segments


def _steady(before: Rect | None, now: Rect, frame: Rect) -> Rect:
    """The crop before, unless the new one is clearly somewhere else."""
    if before and abs(before.cx - now.cx) < DEADBAND * frame.w and abs(before.cy - now.cy) < DEADBAND * frame.h:
        return before
    return now


def _merge(segments: list[Segment]) -> list[Segment]:
    merged: list[Segment] = []
    for segment in segments:
        if merged and merged[-1].crops == segment.crops:
            merged[-1] = Segment(merged[-1].start, segment.end, *segment.crops)
        else:
            merged.append(segment)
    return merged
