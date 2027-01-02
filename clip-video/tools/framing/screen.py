"""Choose which part of the shared screen the bottom panel shows.

The panel never magnifies: it takes the largest panel-shaped area that stays
clear of the camera. Only its position is a choice. It stays at the center of
the picture, where games and videos have their action, and moves only as far as
needed when the activity on the screen is elsewhere.
"""

import cv2
import numpy as np

from tools.framing.geometry import SCREEN_ASPECT, Rect, largest_inside

GRID = 12
DETAIL_STEP = 14
MOTION_STEP = 10
MOTION_WEIGHT = 1.0
# How much activity a move across the full picture must win.
CENTER_PULL = 0.5
STEPS = 48


def clear_area(frame: Rect, camera: Rect | None) -> Rect:
    """The side of the camera that holds the largest panel-shaped area."""
    if camera is None:
        return frame
    sides = (
        Rect(camera.right, 0, frame.w - camera.right, frame.h),
        Rect(0, 0, camera.x, frame.h),
        Rect(0, camera.bottom, frame.w, frame.h - camera.bottom),
        Rect(0, 0, frame.w, camera.y),
    )
    return max(sides, key=lambda side: min(side.w, side.h * SCREEN_ASPECT))


def activity_map(frames: list[np.ndarray]) -> np.ndarray:
    """0..1+ per GRID cell: how much detail and motion it has. Each cell is capped,
    so a dense sidebar of text does not count more than a game picture."""
    gray = np.stack([cv2.GaussianBlur(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (3, 3), 0) for f in frames]).astype(np.float32)
    rows, columns = gray.shape[1] // GRID, gray.shape[2] // GRID
    cells = gray[:, : rows * GRID, : columns * GRID].reshape(len(gray), rows, GRID, columns, GRID)
    spread = cells.max(axis=(2, 4)) - cells.min(axis=(2, 4))
    detail = np.clip(np.median(spread, axis=0) / DETAIL_STEP, 0, 1)
    if len(gray) < 2:
        return detail
    motion = np.abs(np.diff(cells, axis=0)).mean(axis=(2, 4)).mean(axis=0)
    return detail + MOTION_WEIGHT * np.clip(motion / MOTION_STEP, 0, 1)


def choose_screen(frames: list[np.ndarray], camera: Rect | None) -> Rect:
    """Panel-shaped area to show, in sample-frame pixels."""
    height, width = frames[0].shape[:2]
    frame = Rect(0, 0, width, height)
    area = clear_area(frame, camera)
    activity = activity_map(frames)

    def shown(rect: Rect) -> float:
        """Activity inside ``rect``. Cells on its border count in part."""
        rows, columns = (np.arange(n) * GRID for n in activity.shape)
        in_rows = np.clip(np.minimum(rows + GRID, rect.bottom) - np.maximum(rows, rect.y), 0, GRID)
        in_columns = np.clip(np.minimum(columns + GRID, rect.right) - np.maximum(columns, rect.x), 0, GRID)
        return float(in_rows @ activity @ in_columns)

    total = shown(area) or 1.0

    def value(rect: Rect) -> float:
        away = abs(rect.cx - frame.cx) / width + abs(rect.cy - frame.cy) / height
        return shown(rect) / total - CENTER_PULL * away

    places = {
        largest_inside(area, SCREEN_ASPECT, area.x + area.w * i / STEPS, area.y + area.h * i / STEPS)
        for i in range(STEPS + 1)
    } | {largest_inside(area, SCREEN_ASPECT, frame.cx, frame.cy)}
    return max(places, key=value)
