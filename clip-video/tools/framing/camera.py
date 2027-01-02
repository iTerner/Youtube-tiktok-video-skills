"""Find the streamer camera in every shot.

A webcam overlay is a rectangle with a face in it and straight borders around it.
Faces say roughly where it is. The borders say exactly where it is. When the
borders fade into the screen, the room behind the streamer still looks the same. An editor
punch-in scales the whole picture, so the camera keeps its shape and only
changes size: a rectangle with another shape is not the camera.
"""

from dataclasses import dataclass
from itertools import product

import cv2
import numpy as np

from tools.framing.geometry import Rect
from tools.framing.media import Shot
from tools.layout import detect_faces

FACE_SCORE = 0.6
FACES_PER_SHOT = 12
LINES_PER_SIDE = 14
MAX_CANDIDATES = 60
MIN_LINE = 0.35
MIN_CAMERA = (0.10, 0.12)
MAX_CAMERA = (0.75, 0.85)
INNERMOST_SHARE = 0.8
MIN_RESCALE = 1.08
CLEAR_BORDER = 0.6
SAME_ROOM = 0.4
CLEAR_ROOM = 0.8
# Borders plus room, each at most 1. A hand in front of the face hides the room, not the borders.
CLEAR_FIT = 1.0
SAME_RECT_IOU = 0.95
FULL_CAMERA_FACE_H = 0.22
# A shorter shot without evidence keeps the camera of the shot next to it.
MAX_GUESS_S = 3.0


@dataclass
class CameraView:
    """The camera in one shot. ``rect`` is None when the camera fills the whole picture."""

    rect: Rect | None
    face: Rect | None


def _detect_faces(shot: Shot) -> list[list[Rect]]:
    step = max(1, len(shot.frames) // FACES_PER_SHOT)
    return [
        [Rect(*face) for face in detect_faces(frame, FACE_SCORE)]
        for frame in shot.frames[::step]
    ]


def _border_maps(frames: list[np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    """Boolean maps of vertical and horizontal border pixels.

    The mean picture keeps a border that does not move and blurs content that does.
    """
    mean = np.mean([cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in frames], axis=0, dtype=np.float32)

    def ridge(image: np.ndarray) -> np.ndarray:
        # Column i: the step between pixels i-1 and i, tolerant to a one-pixel soft border.
        step = np.zeros_like(image)
        step[:, 1:-1] = np.abs(image[:, 2:] - image[:, :-2])
        near = cv2.blur(step, (13, 1))
        return (step > 2.5) & (step > 1.8 * near)

    vertical = ridge(mean)
    horizontal = ridge(mean.T).T
    return vertical, horizontal


def _coverage(lines: np.ndarray) -> np.ndarray:
    """Prefix sums along each line, after a one-pixel tolerance across it."""
    thick = cv2.dilate(lines.astype(np.uint8), np.ones((1, 3), np.uint8))
    return np.vstack([np.zeros((1, thick.shape[1])), np.cumsum(thick, axis=0, dtype=np.float64)])


def _outward(scores: np.ndarray, start: int, step: int) -> list[int]:
    """Border positions from the face (``start``) to the picture edge, nearest first."""
    edge = 0 if step < 0 else len(scores) - 1
    picked: list[int] = []
    at = start
    while len(picked) < LINES_PER_SIDE and 2 < at < len(scores) - 3:
        near = scores[max(0, at - 3):at + 4]
        if scores[at] >= MIN_LINE and scores[at] == near.max():
            picked.append(at)
            at += 4 * step
        else:
            at += step
    return [*picked, edge]


class BorderFinder:
    """Scores rectangles in one shot by how complete their borders are."""

    def __init__(self, shot: Shot):
        self.h, self.w = shot.frames[0].shape[:2]
        vertical, horizontal = _border_maps(shot.frames)
        self._columns = _coverage(vertical)
        self._rows = _coverage(horizontal.T)

    @staticmethod
    def _line_scores(sums: np.ndarray, a: int, b: int) -> np.ndarray:
        """Covered share of every line from a to b.

        A camera border runs into its corner. So an end that is not on the picture
        edge must be covered too, or chat text below the camera makes it longer.
        """
        end = max(4, (b - a) // 16)
        score = (sums[b] - sums[a]) / max(1, b - a)
        if a > 2:
            score = np.minimum(score, 2 * (sums[min(b, a + end)] - sums[a]) / end)
        if b < len(sums) - 3:
            score = np.minimum(score, 2 * (sums[b] - sums[max(a, b - end)]) / end)
        return score

    def _column_scores(self, y0: int, y1: int) -> np.ndarray:
        return self._line_scores(self._columns, y0, y1)

    def _row_scores(self, x0: int, x1: int) -> np.ndarray:
        return self._line_scores(self._rows, x0, x1)

    def score(self, rect: Rect) -> float:
        """0..1. The weakest side decides. The edge of the picture is a free border."""
        x0, x1 = max(0, round(rect.x)), min(self.w, round(rect.right))
        y0, y1 = max(0, round(rect.y)), min(self.h, round(rect.bottom))
        return min(
            self._pair(self._column_scores(y0, y1), x0, x1),
            self._pair(self._row_scores(x0, x1), y0, y1),
        )

    @staticmethod
    def _pair(scores: np.ndarray, low: int, high: int) -> float:
        """Score of two opposite sides. ``scores`` has one value per line position."""
        # One pixel of tolerance: the same camera moves by a pixel between shots.
        near = lambda at: float(scores[max(0, at - 1):at + 2].max())
        return min(
            near(low) if low > 2 else 1.0,
            near(high) if high < len(scores) - 2 else 1.0,
        )

    def around(self, face: Rect) -> list[tuple[float, Rect]]:
        """Possible camera rectangles around ``face``, best first."""
        y0, y1 = max(0, round(face.y)), min(self.h, round(face.bottom))
        x0, x1 = max(0, round(face.x)), min(self.w, round(face.right))
        if y1 - y0 < 4 or x1 - x0 < 4:
            return []
        columns, rows = self._column_scores(y0, y1), self._row_scores(x0, x1)
        spans_x = self._spans(_outward(columns, x0, -1), _outward(columns, x1, 1), self.w, 0)
        spans_y = self._spans(_outward(rows, y0, -1), _outward(rows, y1, 1), self.h, 1)
        rows_of = {span: self._row_scores(*span) for span in spans_x}
        columns_of = {span: self._column_scores(*span) for span in spans_y}
        found = []
        for (left, right), (top, bottom) in product(spans_x, spans_y):
            score = min(
                self._pair(columns_of[top, bottom], left, right),
                self._pair(rows_of[left, right], top, bottom),
            )
            if score >= MIN_LINE and not (right - left == self.w or bottom - top == self.h):
                found.append((score, Rect(left, top, right - left, bottom - top)))
        return sorted(found, key=lambda item: -item[0])

    @staticmethod
    def _spans(lows: list[int], highs: list[int], size: int, axis: int) -> list[tuple[int, int]]:
        ends = ((low, size if high >= size - 1 else high) for low, high in product(lows, highs))
        return [(a, b) for a, b in ends if MIN_CAMERA[axis] <= (b - a) / size <= MAX_CAMERA[axis]]


def _median_rect(rects: list[Rect]) -> Rect:
    return Rect(*(float(np.median([getattr(r, k) for r in rects])) for k in ("x", "y", "w", "h")))


def _face_groups(faces: list[list[Rect]]) -> list[Rect]:
    """Median face of each place where a face stays during the shot."""
    groups: list[list[Rect]] = []
    for face in (f for frame in faces for f in frame):
        for group in groups:
            seed = group[0]
            if abs(face.cx - seed.cx) < seed.w and abs(face.cy - seed.cy) < seed.h:
                group.append(face)
                break
        else:
            groups.append([face])
    needed = max(1, len(faces) / 3)
    return [_median_rect(g) for g in groups if len(g) >= needed]


def _face_in(faces: list[list[Rect]], area: Rect) -> tuple[Rect | None, float]:
    """Median of the largest face inside ``area``, and the share of frames that have one."""
    inside = [
        max(hits, key=lambda f: f.area)
        for frame in faces
        if (hits := [f for f in frame if area.contains(f.cx, f.cy)])
    ]
    return (_median_rect(inside) if inside else None), len(inside) / max(1, len(faces))


def _usual_camera(
    shots: list[Shot], faces, finders: list[BorderFinder], candidates: list[list[tuple[float, Rect]]]
) -> Rect | None:
    """The rectangle that has good borders for most of the clip.

    Chat below or above the camera wraps at the camera width, so its text rows
    look like more horizontal borders. They are always outside the real one: the
    left and right sides come from the best vote, and the height is the smallest
    good one.
    """

    pool = {rect for found in candidates for _, rect in found[:MAX_CANDIDATES]}
    if not pool:
        return None
    votes = {
        rect: sum(
            shot.duration * finder.score(rect) * _face_in(shot_faces, rect)[1]
            for shot, shot_faces, finder in zip(shots, faces, finders)
        )
        for rect in pool
    }
    best = max(pool, key=votes.get)
    same_sides = [r for r in pool if abs(r.x - best.x) <= 2 and abs(r.right - best.right) <= 2]
    enough = INNERMOST_SHARE * votes[best]
    return min((rect for rect in same_sides if votes[rect] >= enough), key=lambda rect: rect.h)


def _rescaled(usual: Rect, frame: Rect) -> list[Rect]:
    """Every place the usual camera can go when the editor changes the picture scale.

    Both directions: in a clip that is mostly a punch-in, the usual camera is the large one.
    """
    # A side on the picture edge stays there. Otherwise try the usual zoom centers.
    anchors_x = (0.0,) if usual.x <= 2 else (1.0,) if usual.right >= frame.w - 2 else (0.0, 0.5, 1.0)
    anchors_y = (0.0,) if usual.y <= 2 else (1.0,) if usual.bottom >= frame.h - 2 else (0.0, 0.5, 1.0)
    widths = np.arange(frame.w * MIN_CAMERA[0], frame.w * MAX_CAMERA[0], 2.0)
    widths = widths[np.abs(np.log(widths / usual.w)) > np.log(MIN_RESCALE)]
    places = []
    # The measured height can be a few pixels off, and scaling makes that larger.
    for width, stretch, ax, ay in product(widths, (0.98, 0.99, 1.0, 1.01, 1.02), anchors_x, anchors_y):
        scale = width / usual.w
        rect = Rect(
            usual.x * scale - (scale - 1) * ax * frame.w,
            usual.y * scale - (scale - 1) * ay * frame.h,
            width,
            usual.h * scale * stretch,
        )
        if rect.h <= frame.h * MAX_CAMERA[1] and rect.intersection(frame) >= 0.99 * rect.area:
            places.append(rect)
    return places


def find_cameras(shots: list[Shot]) -> list[CameraView | None]:
    """The camera in every shot, in sample-frame pixels. None: the shot gives no evidence."""
    faces = [_detect_faces(shot) for shot in shots]
    finders = [BorderFinder(shot) for shot in shots]
    candidates = [
        sorted(
            (item for face in _face_groups(shot_faces) for item in finder.around(face)),
            key=lambda item: -item[0],
        )
        for shot_faces, finder in zip(faces, finders)
    ]
    usual = _usual_camera(shots, faces, finders, candidates)
    views: list[CameraView | None] = [None] * len(shots)
    if usual:
        scores = [finder.score(usual) for finder in finders]
        # The shots with the best borders show what the room looks like, in each light.
        clear = min(CLEAR_BORDER, max(scores))
        known = [i for i, score in enumerate(scores) if score >= clear]
        rooms = [_room(shots[i], usual) for i in known]
        for i, shot in enumerate(shots):
            if i in known:
                views[i] = CameraView(usual, _face_in(faces[i], usual)[0])
                continue
            # Unclear shot: the camera is where the borders and the room fit best together.
            here = finders[i].score(usual) + _alike(shot, usual, rooms)
            fit, rescaled = _at_other_scale(shot, usual, finders[i], rooms)
            if rescaled and fit > max(here, CLEAR_FIT):
                views[i] = CameraView(rescaled, _face_in(faces[i], rescaled)[0])
            elif _alike(shot, usual, rooms) >= SAME_ROOM:
                views[i] = CameraView(usual, _face_in(faces[i], usual)[0])
        # An arm in front of a dark border hides it. Then only a place that other shots prove counts.
        proven = {view.rect for view in views if view}
        for i, shot in enumerate(shots):
            if views[i] is None:
                rect = max(proven, key=lambda place: _alike(shot, place, rooms))
                if _alike(shot, rect, rooms) >= CLEAR_ROOM:
                    views[i] = CameraView(rect, _face_in(faces[i], rect)[0])
    views = [view or _full_frame_view(*shot) for view, *shot in zip(views, faces, finders)]
    return _snap(_fill_gaps(shots, views))


def _snap(views: list[CameraView | None]) -> list[CameraView | None]:
    """Give consecutive shots of the same camera one rectangle, without pixel jitter."""
    last = None
    for view in views:
        if view and view.rect:
            if last and view.rect.iou(last) > SAME_RECT_IOU:
                view.rect = last
            last = view.rect
    return views


def _fill_gaps(shots: list[Shot], views: list[CameraView | None]) -> list[CameraView | None]:
    known = [i for i, view in enumerate(views) if view]
    filled = list(views)
    for i, shot in enumerate(shots):
        if views[i] is None and known and shot.duration <= MAX_GUESS_S:
            filled[i] = views[max((k for k in known if k < i), default=known[0])]
    return filled


def _room(shot: Shot, camera: Rect) -> np.ndarray:
    """Small mean picture of the camera area."""
    x0, y0, x1, y1 = (round(v) for v in (camera.x, camera.y, camera.right, camera.bottom))
    crops = [cv2.resize(f[y0:y1, x0:x1], (48, 36), interpolation=cv2.INTER_AREA) for f in shot.frames]
    return np.mean(crops, axis=0, dtype=np.float32)


def _similarity(a: np.ndarray, b: np.ndarray) -> float:
    """Correlation, -1..1. It ignores brightness and contrast."""
    if a.std() < 1 or b.std() < 1:
        return 0.0
    return float(np.corrcoef(a.ravel(), b.ravel())[0, 1])


def _alike(shot: Shot, camera: Rect, rooms: list[np.ndarray]) -> float:
    """How well the picture in ``camera`` fits the streamer's room, at most 1."""
    room = _room(shot, camera)
    return max(_similarity(room, known) for known in rooms)


def _at_other_scale(
    shot: Shot, usual: Rect, finder: BorderFinder, rooms: list[np.ndarray]
) -> tuple[float, Rect | None]:
    """The best place of the camera when the editor changed the picture scale, with its fit.

    Neither sign is enough alone: a dark room has weak borders, and an app window has
    clear borders without the room.
    """
    places = ((finder.score(place), place) for place in _rescaled(usual, Rect(0, 0, finder.w, finder.h)))
    return max(
        ((score + _alike(shot, place, rooms), place) for score, place in places if score >= MIN_LINE),
        key=lambda item: item[0],
        default=(0.0, None),
    )


def _full_frame_view(faces, finder: BorderFinder) -> CameraView | None:
    face, share = _face_in(faces, Rect(0, 0, finder.w, finder.h))
    if face is not None and share >= 0.5 and face.h >= FULL_CAMERA_FACE_H * finder.h:
        return CameraView(None, face)
    return None
