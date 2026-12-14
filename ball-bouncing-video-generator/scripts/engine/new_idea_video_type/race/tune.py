"""Find knob values that make a race finish close, late, and on time."""

from __future__ import annotations

import random
from dataclasses import dataclass, replace
from typing import Callable

from new_idea_video_type.race.rules import RaceError
from new_idea_video_type.race.solve import solve
from new_idea_video_type.race.spec import MAX_DELAY_MS, Race, validate
from new_idea_video_type.race.timeline import Timeline

GAP_MS = (100, 300)
GAP_AIM_MS = 180
PACK_MS = 2000
PACK_FLOOR_MS = 300
PACK_STEP_MS = 700
COMEBACK_MS = 1000
SAMPLE_MS = 100
PERIOD_MS = (500, 2500)
FIRST_PERIOD_MS = 1000
END_SLACK_MS = 50
ROUNDS = 8
MAX_KNOB = 10**60
TOO_SLOW = 10**30


@dataclass(frozen=True)
class TuneReport:
    passed: bool
    reasons: tuple[str, ...]
    winner: int
    order: tuple[int, ...]
    gaps_ms: tuple[int, ...]
    trailing: float
    period_ms: int
    end_ms: int
    knobs: tuple[tuple[str, int], ...]


class TuneFailed(RaceError):
    def __init__(self, report: TuneReport, race: Race | None = None):
        super().__init__("; ".join(report.reasons) or "tune failed")
        self.report = report
        self.race = race


def tune(race: Race) -> tuple[Race, Timeline, TuneReport]:
    """The race with every knob set, its timeline, and how it scored."""
    validate(race)
    target = round(race.length_s * 1000)
    if race.period_ms:
        timeline = solve(race, race.period_ms)
        winner = race.winner or timeline.order()[0]
        return race, timeline, _report(race, timeline, winner, (), target)
    best = None
    for winner in _candidates(race):
        result = _tune_for(replace(race, winner=winner), target)
        if result[2].passed:
            return result
        best = best or result
    return best


def is_round(value: int) -> bool:
    """True when the value is 1, 2, or 5 times a power of ten: 1, 500, 10,000."""
    return value >= 1 and str(value).rstrip("0") in {"1", "2", "5"}


def roundest(low: int, high: int, aim: int) -> int:
    """Fewest significant digits first, then a 1, 2 or 5 lead, then nearest the aim."""
    for power in range(len(str(high)), -1, -1):
        step = 10**power
        first = -(-low // step) * step
        if first > high:
            continue
        found = range(first, high + 1, step)
        nice = [value for value in found if int(str(value).rstrip("0")) in (1, 2, 5)]
        return min(nice or found, key=lambda value: abs(value - aim))
    return low


def _candidates(race: Race) -> list[int]:
    if race.winner:
        return [race.winner]
    numbers = list(range(1, len(race.lanes) + 1))
    random.Random(race.seed).shuffle(numbers)
    return numbers


def _tune_for(race: Race, target: int) -> tuple[Race, Timeline, TuneReport]:
    knobs = _knobs(race)
    period = FIRST_PERIOD_MS
    for _ in range(ROUNDS):
        race = _set_gaps(race, knobs, period)
        period = _fit_period(race, target)
        if not _report(race, solve(race, period), race.winner, (), target).reasons:
            break
    pinned = replace(race, period_ms=period)
    timeline = solve(pinned, period)
    return pinned, timeline, _report(pinned, timeline, race.winner, tuple(knobs.values()), target)


def _knobs(race: Race) -> dict[int, str]:
    """The knob that moves each losing lane's finish, by lane number."""
    losers = [number for number in range(1, len(race.lanes) + 1) if number != race.winner]
    if race.floors.tune:
        return {losers[0]: f"hp.{race.floors.tune}"}
    named = {n: f"lane{n}.{race.lanes[n - 1].tune}" for n in losers if race.lanes[n - 1].tune}
    return named or {n: f"lane{n}.count" for n in losers}


def _set_gaps(race: Race, knobs: dict[int, str], period: int) -> Race:
    losers = [number for number in solve(race, period).order() if number != race.winner]
    second_gap = 0
    for place, lane in enumerate(losers):
        if place == 0:
            low, high, aim = GAP_MS[0], GAP_MS[1], GAP_AIM_MS
        else:
            low = second_gap + PACK_FLOOR_MS
            high = second_gap + PACK_MS
            aim = second_gap + PACK_STEP_MS * place
        if lane in knobs:
            race = _search(race, period, lane, knobs[lane], low, high, aim)
        race = _nudge_delay(race, period, lane, low, high, aim)
        if place == 0:
            second_gap = _gap(race, period, lane)
    return race


def _gap(race: Race, period: int, lane: int) -> int:
    try:
        timeline = solve(race, period)
    except RaceError:
        return TOO_SLOW
    return timeline.finish_ms(lane) - timeline.finish_ms(race.winner)


def _search(race: Race, period: int, lane: int, name: str, low: int, high: int, aim: int) -> Race:
    def gap(value: int) -> int:
        return _gap(_set(race, name, value), period, lane)

    least = _least(race, name)
    current = max(_get(race, name), least)
    rising = gap(current + max(1, current // 10)) >= gap(current)
    if rising:
        first_in = _first(lambda v: gap(v) >= low, least)
        first_out = _first(lambda v: gap(v) > high, least)
        at_aim = _first(lambda v: gap(v) >= aim, least)
    else:
        first_in = _first(lambda v: gap(v) <= high, least)
        first_out = _first(lambda v: gap(v) < low, least)
        at_aim = _first(lambda v: gap(v) <= aim, least)
    if first_in is None:
        chosen = None
    else:
        last_in = MAX_KNOB if first_out is None else first_out - 1
        if first_in <= last_in:
            chosen = roundest(first_in, last_in, at_aim or first_in)
        else:
            short = first_in - 1 if rising else first_out
            chosen = max(short, least)
    if not name.endswith(".count"):
        return race if chosen is None else _set(race, name, chosen)
    if chosen is not None and is_round(chosen):
        return _set(race, name, chosen)
    return _snap_count(race, period, lane, low, high, aim, chosen or current)


def _round_counts(low: int, high: int) -> list[int]:
    found = []
    for power in range(60):
        for digit in (1, 2, 5):
            value = digit * 10**power
            if value > high:
                return found
            if value >= low:
                found.append(value)
    return found


def _snap_count(race: Race, period: int, lane: int, low: int, high: int, aim: int, exact: int) -> Race:
    """The nearest 1/2/5 count whose own last floor can still hit the gap."""
    for factor in (4, 10, 100):
        band = _round_counts(max(1, exact // factor), max(exact * factor, exact))
        band.sort(key=lambda count: exact / count if count < exact else count / exact)
        for count in band:
            fitted = _fit_last(race, period, lane, count, low, high, aim)
            if fitted is not None:
                return fitted
    return race


def _fit_last(race: Race, period: int, lane: int, count: int, low: int, high: int, aim: int) -> Race | None:
    """Set this lane's last floor so its gap lands on the aim. None when no HP can."""
    base = _set(race, f"lane{lane}.count", count)
    base = _set(base, f"lane{lane}.delay", 0)
    base = _set(base, f"lane{lane}.last", 0)
    shared = base.floors.hp()[-1]

    def gap(last: int) -> int:
        return _gap(_set(base, f"lane{lane}.last", last), period, lane)

    if gap(1) > high:
        return None
    cap = max(shared, 1)
    while gap(cap) < low:
        if cap > 10**18:
            return None
        cap *= 2
    target = _first(lambda value: gap(value) >= aim, 1)
    if target is None:
        return None
    if target > 1 and low <= gap(target - 1) <= high:
        if gap(target) > high or abs(gap(target - 1) - aim) <= abs(gap(target) - aim):
            target -= 1
    if low <= gap(target) <= high:
        value = 0 if target == shared else target
        return _set(base, f"lane{lane}.last", value)
    for last in (target - 1, target):
        if last < 1:
            continue
        nudged = _nudge_delay(_set(base, f"lane{lane}.last", last), period, lane, low, high, aim)
        if low <= _gap(nudged, period, lane) <= high:
            return nudged
    return None


def _first(holds: Callable[[int], bool], start: int) -> int | None:
    """The smallest value >= start where `holds` turns true (it must stay true after)."""
    if holds(start):
        return start
    low, high = start, start * 2 + 1
    while not holds(high):
        if high > MAX_KNOB:
            return None
        low, high = high, high * 2
    while high - low > 1:
        middle = (low + high) // 2
        if holds(middle):
            high = middle
        else:
            low = middle
    return high


def _nudge_delay(race: Race, period: int, lane: int, low: int, high: int, aim: int) -> Race:
    gap = _gap(race, period, lane)
    if low <= gap <= high:
        return race
    wanted = race.lanes[lane - 1].delay_ms + aim - gap
    if 0 <= wanted <= MAX_DELAY_MS:
        return _set(race, f"lane{lane}.delay", wanted)
    return race


def _fit_period(race: Race, target: int) -> int:
    def end(period: int) -> int:
        try:
            return solve(race, period).end_ms
        except RaceError:
            return TOO_SLOW

    low, high = PERIOD_MS
    if end(low) >= target:
        return low
    if end(high) <= target:
        return high
    while high - low > 1:
        middle = (low + high) // 2
        if end(middle) < target:
            low = middle
        else:
            high = middle
    return low if target - end(low) <= end(high) - target else high


def _least(race: Race, name: str) -> int:
    target, kind = name.split(".")
    if kind == "rule":
        return 1 if race.lanes[int(target[4:]) - 1].count_rule.op == "+" else 2
    return 1


def _get(race: Race, name: str) -> int:
    target, kind = name.split(".")
    if target == "hp":
        plan = race.floors
        return plan.start if kind == "base" else plan.hp()[-1]
    lane = race.lanes[int(target[4:]) - 1]
    return {
        "count": lane.count,
        "rule": lane.count_rule.amount,
        "delay": lane.delay_ms,
        "last": lane.last_hp,
    }[kind]


def _set(race: Race, name: str, value: int) -> Race:
    target, kind = name.split(".")
    if target == "hp":
        field = "start" if kind == "base" else "last"
        return replace(race, floors=replace(race.floors, **{field: value}))
    index = int(target[4:]) - 1
    lane = race.lanes[index]
    if kind == "count":
        lane = replace(lane, count=value)
    elif kind == "rule":
        lane = replace(lane, count_rule=replace(lane.count_rule, amount=value))
    elif kind == "last":
        lane = replace(lane, last_hp=value)
    else:
        lane = replace(lane, delay_ms=value)
    return replace(race, lanes=race.lanes[:index] + (lane,) + race.lanes[index + 1 :])


def _report(
    race: Race, timeline: Timeline, winner: int, knob_names: tuple[str, ...], target: int
) -> TuneReport:
    order = timeline.order()
    gaps = tuple(timeline.gap_ms(place) for place in range(2, len(order) + 1))
    win_ms = timeline.finish_ms(winner)
    trailing = _trailing(timeline, winner, win_ms)
    reasons = []
    if race.natural_finish:
        if not gaps[0]:
            reasons.append("the first two lanes finish in the same millisecond")
        if gaps[-1] > GAP_MS[1]:
            reasons.append(f"last place is {gaps[-1] / 1000:.3f} s behind, expected at most 0.30 s")
        if abs(timeline.end_ms - target) > END_SLACK_MS:
            reasons.append(f"the race ends at {timeline.end_ms / 1000:.2f} s, expected {race.length_s:.2f} s")
        return TuneReport(not reasons, tuple(reasons), order[0], order, gaps, trailing,
                          timeline.period_ms, timeline.end_ms, ())
    if order[0] != winner:
        reasons.append(f"lane {winner} does not win: lane {order[0]} finishes first")
    elif not GAP_MS[0] <= gaps[0] <= GAP_MS[1]:
        reasons.append(f"2nd place is {gaps[0] / 1000:.2f} s behind; it must be 0.10 to 0.30 s")
    if order[0] == winner and any(gap > gaps[0] + PACK_MS for gap in gaps[1:]):
        reasons.append("a lane finishes more than 2.00 s after 2nd place")
    if not timeline.behind(winner, win_ms - COMEBACK_MS):
        reasons.append(
            f"lane {winner} already leads 1 s before it finishes, so there is no "
            "last-second overtake; give it a slower start or let another lane win"
        )
    if trailing < race.min_trailing:
        reasons.append(
            f"lane {winner} trails for {trailing:.0%} of the race; "
            f"it must trail for at least {race.min_trailing:.0%}"
        )
    if abs(timeline.end_ms - target) > END_SLACK_MS:
        reasons.append(
            f"the race ends at {timeline.end_ms / 1000:.2f} s, not {target / 1000:.2f} s: "
            f"the bounce period is stuck at {timeline.period_ms} ms, so change the floor HP"
        )
    knobs = tuple((name, _get(race, name)) for name in knob_names)
    extras = tuple(
        (f"lane{number}.{kind}", value)
        for number, lane in enumerate(race.lanes, start=1)
        for kind, value in (("last_floor", lane.last_hp), ("delay", lane.delay_ms))
        if value
    )
    return TuneReport(
        not reasons, tuple(reasons), winner, order, gaps, trailing,
        timeline.period_ms, timeline.end_ms, knobs + extras,
    )


def _trailing(timeline: Timeline, winner: int, win_ms: int) -> float:
    samples = range(0, win_ms, SAMPLE_MS)
    behind = sum(1 for t in samples if timeline.behind(winner, t))
    return behind / max(1, len(samples))
