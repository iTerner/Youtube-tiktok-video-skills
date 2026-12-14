"""A solved race: when each lane hits, breaks, and finishes."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass

from new_idea_video_type.race.rules import DamageRule

FEW_BALLS = 32
CARD_HOLD_MS = 1000
LAST_HOLD_MS = 500


@dataclass(frozen=True)
class Stretch:
    """Time on one floor while the lane's count stays the same."""

    floor: int
    start_ms: int
    end_ms: int
    count: int
    hp_start: int
    first_hit: int
    period_ms: int

    def hits_by(self, t_ms: int) -> int:
        if t_ms < self.start_ms:
            return 0
        return self.count * (min(t_ms, self.end_ms) - self.start_ms) // self.period_ms

    def hit_times(self, a_ms: int, b_ms: int) -> list[int]:
        stop = min(b_ms, self.end_ms + 1)
        k = max(1, self.count * (a_ms - self.start_ms) // self.period_ms)
        times = []
        while True:
            t = self.start_ms + -(-k * self.period_ms // self.count)
            if t >= stop:
                return times
            if t >= a_ms:
                times.append(t)
            k += 1


@dataclass(frozen=True)
class LaneTimeline:
    floor_hp: tuple[int, ...]
    breaks_ms: tuple[int, ...]
    stretches: tuple[Stretch, ...]
    count_ms: tuple[int, ...]
    counts: tuple[int, ...]
    damage_rule: DamageRule
    period_ms: int

    @property
    def finish_ms(self) -> int:
        return self.breaks_ms[-1]

    def floor_at(self, t_ms: int) -> int:
        """Floors broken by t_ms; a break counts from its own millisecond."""
        return bisect_right(self.breaks_ms, t_ms)

    def count_at(self, t_ms: int) -> int:
        return self.counts[max(0, bisect_right(self.count_ms, t_ms) - 1)]

    def hits_done(self, t_ms: int) -> int:
        return sum(stretch.hits_by(t_ms) for stretch in self.stretches)

    def damage_per_hit_at(self, t_ms: int) -> int:
        rule = self.damage_rule
        return rule.at(self.floor_at(t_ms) if rule.per == "floor" else self.hits_done(t_ms))

    def hp_left_at(self, t_ms: int) -> int:
        """HP left on the floor being hit; the next floor's full HP right at a break."""
        broken = self.floor_at(t_ms)
        if broken >= len(self.floor_hp):
            return 0
        current = None
        for stretch in self.stretches:
            if stretch.floor == broken + 1 and stretch.start_ms <= t_ms:
                current = stretch
        if current is None:
            return self.floor_hp[broken]
        dealt = self.damage_rule.total(current.first_hit, current.hits_by(t_ms), broken)
        return max(0, current.hp_start - dealt)

    def progress(self, t_ms: int) -> float:
        broken = self.floor_at(t_ms)
        if broken >= len(self.floor_hp):
            return float(broken)
        return broken + 1 - self.hp_left_at(t_ms) / self.floor_hp[broken]

    def hits_between(self, a_ms: int, b_ms: int) -> tuple[int, ...]:
        times: list[int] = []
        for stretch in self.stretches:
            if stretch.count <= FEW_BALLS and stretch.start_ms < b_ms and stretch.end_ms >= a_ms:
                times.extend(stretch.hit_times(a_ms, b_ms))
        return tuple(times)

    def hit_rate_at(self, t_ms: int) -> float:
        return self.count_at(t_ms) * 1000 / self.period_ms


@dataclass(frozen=True)
class Timeline:
    lanes: tuple[LaneTimeline, ...]
    period_ms: int

    def finish_ms(self, lane: int) -> int:
        return self.lanes[lane - 1].finish_ms

    def order(self) -> tuple[int, ...]:
        """Lane numbers by finish time; a tie goes to the lower number."""
        numbers = range(1, len(self.lanes) + 1)
        return tuple(sorted(numbers, key=lambda number: (self.finish_ms(number), number)))

    def gap_ms(self, place: int) -> int:
        order = self.order()
        return self.finish_ms(order[place - 1]) - self.finish_ms(order[0])

    @property
    def end_ms(self) -> int:
        first = self.finish_ms(self.order()[0])
        last = max(lane.finish_ms for lane in self.lanes)
        return max(first + CARD_HOLD_MS, last + LAST_HOLD_MS)

    def leader(self, t_ms: int) -> int:
        progress = [lane.progress(t_ms) for lane in self.lanes]
        return progress.index(max(progress)) + 1

    def behind(self, lane: int, t_ms: int) -> bool:
        mine = self.lanes[lane - 1].progress(t_ms)
        return any(
            other.progress(t_ms) > mine
            for number, other in enumerate(self.lanes, start=1)
            if number != lane
        )
