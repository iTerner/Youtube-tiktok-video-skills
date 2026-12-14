"""What a race is: lanes, shared floors, and the choices around them."""

from __future__ import annotations

from dataclasses import dataclass

from new_idea_video_type.race.numbers import format_count
from new_idea_video_type.race.rules import CountRule, DamageRule, RaceError

SHAPES = ("circle", "bullet", "boulder", "pellet", "orb")
COLORS = ("blue", "orange", "green", "pink")
LANE_KNOBS = ("count", "rule")
FLOOR_KNOBS = ("base", "last")
MAX_DELAY_MS = 400
DEFAULT_SUBTITLE = "WHO REACHES THE BOTTOM FIRST?"


@dataclass(frozen=True)
class Lane:
    label: str
    count: int
    shape: str = "circle"
    color: str = ""
    count_rule: CountRule = CountRule()
    damage_rule: DamageRule = DamageRule()
    tune: str = ""
    delay_ms: int = 0
    last_hp: int = 0

    @property
    def name(self) -> str:
        return f"{format_count(self.count)} {self.label}"


@dataclass(frozen=True)
class FloorPlan:
    count: int
    start: int = 0
    factor: int = 0
    listed: tuple[int, ...] = ()
    last: int = 0
    tune: str = ""
    word: str = "FLOORS"

    def hp(self) -> tuple[int, ...]:
        values = self.listed or tuple(self.start * self.factor**k for k in range(self.count))
        return values[:-1] + (self.last,) if self.last else values


@dataclass(frozen=True)
class Race:
    name: str
    lanes: tuple[Lane, ...]
    floors: FloorPlan
    winner: int = 0
    length_s: float = 60.0
    slowmo_s: float = 6.0
    min_trailing: float = 0.6
    title: tuple[str, str] | None = None
    chance: str = ""
    caption: str = ""
    subline: str | None = None
    seed: int = 0
    period_ms: int = 0
    natural_finish: bool = False


def title_lines(race: Race) -> tuple[str, str]:
    if race.title is None:
        return " VS ".join(lane.name for lane in race.lanes), DEFAULT_SUBTITLE
    fields = {}
    for number, lane in enumerate(race.lanes, start=1):
        fields[f"name{number}"] = lane.name
        fields[f"count{number}"] = format_count(lane.count)
    try:
        return race.title[0].format(**fields), race.title[1].format(**fields)
    except (KeyError, IndexError) as exc:
        last = len(race.lanes)
        raise RaceError(
            f"title uses an unknown placeholder {exc}; use {{name1}}..{{name{last}}} "
            f"or {{count1}}..{{count{last}}}"
        ) from exc


def validate(race: Race) -> Race:
    _check_race(race)
    _check_floors(race)
    for number, lane in enumerate(race.lanes, start=1):
        _check_lane(lane, number)
    title_lines(race)
    return race


def _check_race(race: Race) -> None:
    if race.natural_finish:
        if race.period_ms <= 0 or race.winner:
            raise RaceError("natural_finish requires a fixed period_ms and no selected winner")
        if any(lane.last_hp or lane.delay_ms for lane in race.lanes):
            raise RaceError("natural_finish uses the same floors and start time for every lane")
    lanes = len(race.lanes)
    if not 2 <= lanes <= 4:
        raise RaceError(f"a race needs 2 to 4 lanes, got {lanes}")
    if not 0 <= race.winner <= lanes:
        raise RaceError(f"winner must be 1 to {lanes} or random, got {race.winner}")
    if race.length_s < 20:
        raise RaceError(f"length must be at least 20 seconds, got {race.length_s:g}")
    if race.slowmo_s != 0 and race.slowmo_s < 3:
        raise RaceError(f"slow motion must be 0 or at least 3 seconds, got {race.slowmo_s:g}")
    if not 0 <= race.min_trailing <= 1:
        raise RaceError(f"min_trailing must be between 0 and 1, got {race.min_trailing:g}")
    if race.title is not None and len(race.title) != 2:
        raise RaceError(f"a title has exactly 2 lines, got {len(race.title)}")


def _check_floors(race: Race) -> None:
    plan = race.floors
    if not 5 <= plan.count <= 16:
        raise RaceError(f"floors must be 5 to 16, got {plan.count}")
    if plan.listed and len(plan.listed) != plan.count:
        raise RaceError(f"the HP list has {len(plan.listed)} values for {plan.count} floors")
    if min(plan.hp()) < 1:
        raise RaceError("every floor needs at least 1 HP")
    if plan.tune and plan.tune not in FLOOR_KNOBS:
        raise RaceError(f"unknown floor knob {plan.tune!r} (expected base or last)")
    if plan.tune == "base" and plan.listed:
        raise RaceError('hp.base needs a geometric HP like "10 x5", not a list')
    if plan.tune and len(race.lanes) != 2:
        raise RaceError("floor knobs (hp.base, hp.last) only work in 2-lane races")


def _check_lane(lane: Lane, number: int) -> None:
    if lane.count < 1:
        raise RaceError(f"lane {number}: count must be at least 1")
    if lane.shape not in SHAPES:
        raise RaceError(
            f"lane {number}: unknown shape {lane.shape!r} (expected {', '.join(SHAPES)})"
        )
    if lane.color and lane.color not in COLORS:
        raise RaceError(
            f"lane {number}: unknown color {lane.color!r} (expected {', '.join(COLORS)})"
        )
    if lane.tune and lane.tune not in LANE_KNOBS:
        raise RaceError(f"lane {number}: unknown knob {lane.tune!r} (expected count or rule)")
    if lane.tune == "rule" and lane.count_rule.op in ("keep", "squared"):
        raise RaceError(
            f"lane {number}: tune=rule needs a count rule with an amount, like x3/floor"
        )
    if not 0 <= lane.delay_ms <= MAX_DELAY_MS:
        raise RaceError(f"lane {number}: delay must be 0 to {MAX_DELAY_MS} ms")
    if lane.last_hp < 0:
        raise RaceError(f"lane {number}: the last floor's HP cannot be negative")
