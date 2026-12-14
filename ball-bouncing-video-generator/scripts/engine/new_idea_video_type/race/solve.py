"""Turn a race into a timeline with exact whole-number arithmetic."""

from __future__ import annotations

from new_idea_video_type.race.rules import DamageRule, RaceError
from new_idea_video_type.race.spec import Lane, Race
from new_idea_video_type.race.timeline import FEW_BALLS, LaneTimeline, Stretch, Timeline

FALL_SHARE = 0.4
MAX_FEW_BALL_HITS = 1_000_000


def fall_ms(period_ms: int) -> int:
    return round(FALL_SHARE * period_ms)


def solve(race: Race, period_ms: int) -> Timeline:
    hp = race.floors.hp()
    lanes = tuple(
        _solve_lane(lane, number, hp, period_ms)
        for number, lane in enumerate(race.lanes, start=1)
    )
    return Timeline(lanes, period_ms)


def _solve_lane(lane: Lane, number: int, hp: tuple[int, ...], period_ms: int) -> LaneTimeline:
    if lane.last_hp:
        hp = hp[:-1] + (lane.last_hp,)
    rule, damage = lane.count_rule, lane.damage_rule
    count = lane.count
    count_ms, counts = [0], [count]
    next_tick = rule.every_ms or None
    hits = 0
    breaks: list[int] = []
    stretches: list[Stretch] = []
    t = lane.delay_ms + fall_ms(period_ms)

    def change(at_ms: int, new_count: int) -> None:
        nonlocal count
        if new_count != count:
            count = new_count
            count_ms.append(at_ms)
            counts.append(count)

    for floor, floor_hp in enumerate(hp, start=1):
        left = floor_hp
        while True:
            while next_tick is not None and next_tick <= t:
                change(next_tick, rule.apply(count))
                next_tick += rule.every_ms
            _check_growth(damage, count, number)
            need = _hits_to_deal(damage, left, hits, floor - 1)
            if count <= FEW_BALLS and need > MAX_FEW_BALL_HITS:
                raise RaceError(
                    f"lane {number} needs over {MAX_FEW_BALL_HITS:,} hits on floor {floor}; "
                    "raise its count or lower that floor's HP"
                )
            done_ms = t + -(-need * period_ms // count)
            if next_tick is not None and next_tick < done_ms:
                made = count * (next_tick - t) // period_ms
                stretches.append(Stretch(floor, t, next_tick, count, left, hits, period_ms))
                left -= damage.total(hits, made, floor - 1)
                hits += made
                t = next_tick
                continue
            stretches.append(Stretch(floor, t, done_ms, count, left, hits, period_ms))
            hits += need
            breaks.append(done_ms)
            break
        if not rule.every_ms:
            change(done_ms, rule.apply(count))
        t = done_ms + fall_ms(period_ms)
    return LaneTimeline(
        hp, tuple(breaks), tuple(stretches), tuple(count_ms), tuple(counts), damage, period_ms
    )


def _check_growth(damage: DamageRule, count: int, number: int) -> None:
    if damage.per == "hit" and damage.op != "const" and count > FEW_BALLS:
        raise RaceError(
            f"lane {number}: damage that grows per hit needs {FEW_BALLS} balls or fewer, "
            f"but the count reached {count:,}"
        )


def _hits_to_deal(damage: DamageRule, left: int, first: int, broken: int) -> int:
    """The fewest hits whose damage reaches `left`."""
    if damage.op == "const" or damage.per == "floor":
        return -(-left // damage.at(broken))
    high = 1
    while damage.total(first, high, broken) < left:
        high *= 2
    low = high // 2 + 1 if high > 1 else 1
    while low < high:
        middle = (low + high) // 2
        if damage.total(first, middle, broken) >= left:
            high = middle
        else:
            low = middle + 1
    return high
