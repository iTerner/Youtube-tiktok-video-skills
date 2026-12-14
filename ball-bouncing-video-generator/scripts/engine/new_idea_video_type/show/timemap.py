"""Video time and race time. One slow window, 1x everywhere else."""

from __future__ import annotations

from dataclasses import dataclass

from new_idea_video_type.constants import FPS

EASE_S = 0.3


@dataclass(frozen=True)
class TimeMap:
    race_end_ms: int
    finish_ms: int
    slowmo_s: float
    fps: int = FPS

    @property
    def span_s(self) -> float:
        return self.slowmo_s / 3

    @property
    def ease_s(self) -> float:
        return min(EASE_S, self.slowmo_s / 3) if self.slowmo_s else 0.0

    @property
    def held_speed(self) -> float:
        if self.slowmo_s <= self.ease_s:
            return 1.0
        return (self.span_s - self.ease_s) / (self.slowmo_s - self.ease_s)

    @property
    def window(self) -> tuple[float, float]:
        """Race seconds [start, end] covered by the slow window."""
        if self.slowmo_s == 0:
            finish = self.finish_ms / 1000
            return finish, finish
        tail = self.span_s / 3
        start = self.finish_ms / 1000 - 2 * tail
        end = self.finish_ms / 1000 + tail
        if start < 0:
            end -= start
            start = 0.0
        limit = self.race_end_ms / 1000
        if end > limit:
            start -= end - limit
            end = limit
            start = max(0.0, start)
        return start, end

    def video_s(self, race_ms: int) -> float:
        race_s = max(0, race_ms) / 1000
        start, end = self.window
        if self.slowmo_s == 0 or end <= start:
            return min(race_s, self.race_end_ms / 1000)
        if race_s <= start:
            return race_s
        if race_s >= end:
            return start + self.slowmo_s + (min(race_s, self.race_end_ms / 1000) - end)
        return start + self._video_offset(race_s - start)

    def n_frames(self) -> int:
        return max(1, round(self.video_s(self.race_end_ms) * self.fps))

    def race_ms(self, frame: int) -> int:
        if frame == self.n_frames() - 1:
            return self.race_end_ms
        video_s = min(max(frame, 0), self.n_frames() - 1) / self.fps
        start, end = self.window
        if self.slowmo_s == 0 or end <= start or video_s <= start:
            return min(round(video_s * 1000), self.race_end_ms)
        if video_s >= start + self.slowmo_s:
            race_s = end + (video_s - start - self.slowmo_s)
            return min(round(race_s * 1000), self.race_end_ms)
        return min(round((start + self._race_offset(video_s - start)) * 1000), self.race_end_ms)

    def in_slowmo(self, frame: int) -> float:
        if self.slowmo_s == 0:
            return 0.0
        start, _end = self.window
        offset = frame / self.fps - start
        if offset <= 0 or offset >= self.slowmo_s:
            return 0.0
        if offset < self.ease_s:
            return offset / self.ease_s
        if offset > self.slowmo_s - self.ease_s:
            return (self.slowmo_s - offset) / self.ease_s
        return 1.0

    def speed(self, video_s: float) -> float:
        if self.slowmo_s == 0:
            return 1.0
        start, end = self.window
        if end <= start:
            return 1.0
        offset = video_s - start
        if offset <= 0.0 or offset >= self.slowmo_s:
            return 1.0
        mid, ease = self.held_speed, self.ease_s
        if ease <= 0:
            return mid
        if offset <= ease:
            return 1.0 + (mid - 1.0) * offset / ease
        if offset >= self.slowmo_s - ease:
            u = offset - (self.slowmo_s - ease)
            return mid + (1.0 - mid) * u / ease
        return mid

    def race_ms_at(self, video_s: float) -> int:
        """Race milliseconds at a video time. No last-frame special case."""
        start, end = self.window
        if self.slowmo_s == 0 or end <= start or video_s <= start:
            return min(max(round(video_s * 1000), 0), self.race_end_ms)
        if video_s >= start + self.slowmo_s:
            race_s = end + (video_s - start - self.slowmo_s)
            return min(max(round(race_s * 1000), 0), self.race_end_ms)
        return min(max(round((start + self._race_offset(video_s - start)) * 1000), 0), self.race_end_ms)

    def _video_offset(self, race_offset: float) -> float:
        """Video seconds into the window for a race offset inside it."""
        ease, mid, span = self.ease_s, self.held_speed, self.span_s
        first = ease * (1 + mid) / 2
        if race_offset <= first:
            return _quadratic(race_offset, (mid - 1) / (2 * ease), 1)
        middle = mid * (self.slowmo_s - 2 * ease)
        if race_offset <= first + middle:
            return ease + (race_offset - first) / mid
        done = first + middle
        return self.slowmo_s - ease + _quadratic(race_offset - done, (1 - mid) / (2 * ease), mid)

    def _race_offset(self, video_offset: float) -> float:
        """Race seconds into the window for a video offset inside it."""
        ease, mid = self.ease_s, self.held_speed
        if video_offset <= ease:
            return video_offset + (mid - 1) * video_offset * video_offset / (2 * ease)
        if video_offset >= self.slowmo_s - ease:
            u = video_offset - (self.slowmo_s - ease)
            lead = ease * (1 + mid) / 2 + mid * (self.slowmo_s - 2 * ease)
            return lead + mid * u + (1 - mid) * u * u / (2 * ease)
        return ease * (1 + mid) / 2 + mid * (video_offset - ease)


def _quadratic(target: float, a: float, b: float) -> float:
    """Smallest non-negative root of a·t² + b·t − target = 0. `a` may be 0."""
    if abs(a) < 1e-12:
        return target / b
    disc = b * b + 4 * a * target
    return (-b + disc**0.5) / (2 * a)
