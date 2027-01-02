"""Rectangles and output panel sizes. All other framing modules build on these."""

from dataclasses import dataclass

OUTPUT_W = 1080
OUTPUT_H = 1920
CAMERA_PANEL_H = 768
SCREEN_PANEL_H = OUTPUT_H - CAMERA_PANEL_H
CAMERA_ASPECT = OUTPUT_W / CAMERA_PANEL_H
SCREEN_ASPECT = OUTPUT_W / SCREEN_PANEL_H
OUTPUT_ASPECT = OUTPUT_W / OUTPUT_H


@dataclass(frozen=True)
class Rect:
    """Axis-aligned rectangle. Units are pixels or 0..1 fractions, as the caller states."""

    x: float
    y: float
    w: float
    h: float

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h

    @property
    def cx(self) -> float:
        return self.x + self.w / 2

    @property
    def cy(self) -> float:
        return self.y + self.h / 2

    @property
    def area(self) -> float:
        return max(0.0, self.w) * max(0.0, self.h)

    def scaled(self, sx: float, sy: float) -> "Rect":
        return Rect(self.x * sx, self.y * sy, self.w * sx, self.h * sy)

    def inset(self, margin: float) -> "Rect":
        return Rect(self.x + margin, self.y + margin, self.w - 2 * margin, self.h - 2 * margin)

    def contains(self, x: float, y: float) -> bool:
        return self.x <= x <= self.right and self.y <= y <= self.bottom

    def intersection(self, other: "Rect") -> float:
        w = min(self.right, other.right) - max(self.x, other.x)
        h = min(self.bottom, other.bottom) - max(self.y, other.y)
        return max(0.0, w) * max(0.0, h)

    def iou(self, other: "Rect") -> float:
        shared = self.intersection(other)
        return shared / max(1e-9, self.area + other.area - shared)

    def even(self) -> "Rect":
        """Whole, even pixels (yuv420p crops need them). Equal sizes stay equal at any position."""
        return Rect(*(int(v // 2 * 2) for v in (self.x, self.y)), *(max(2, int(v // 2 * 2)) for v in (self.w, self.h)))


def largest_inside(bounds: Rect, aspect: float, cx: float, cy: float) -> Rect:
    """Largest ``aspect`` rectangle inside ``bounds``, as near as possible to (cx, cy)."""
    w = min(bounds.w, bounds.h * aspect)
    h = w / aspect
    x = min(max(cx - w / 2, bounds.x), bounds.right - w)
    y = min(max(cy - h / 2, bounds.y), bounds.bottom - h)
    return Rect(x, y, w, h)
