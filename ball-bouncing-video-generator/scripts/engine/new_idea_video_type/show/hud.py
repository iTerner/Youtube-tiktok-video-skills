"""The words on one frame. Every number comes from the Timeline."""

from __future__ import annotations

from dataclasses import dataclass

from new_idea_video_type.race.numbers import format_count, format_seconds
from new_idea_video_type.race.rules import CountRule, DamageRule
from new_idea_video_type.race.spec import Race, title_lines
from new_idea_video_type.race.timeline import Timeline
from new_idea_video_type.show.layout import lane_color_name

_ORDINALS = ("1ST", "2ND", "3RD", "4TH")
_FIXED_LABELS = {"BBS"}


@dataclass(frozen=True)
class LaneHud:
    name: str
    count_text: str
    floor_text: str
    badge: str
    detail: str
    leader: bool
    floor_hp_texts: tuple[str, ...]
    place: str | None
    formula: str = ""


@dataclass(frozen=True)
class Card:
    headline: str
    margin: str
    subline: str


@dataclass(frozen=True)
class HudFrame:
    title: tuple[str, str]
    rule: str
    chance: str
    bubble: str
    slowmo: float
    lanes: tuple[LaneHud, ...]
    card: Card | None


def badge(rule: CountRule) -> str:
    if rule.op == "keep":
        return "NEVER CHANGES"
    if rule.op == "^":
        mark = "CUBED" if rule.amount == 3 else f"COUNT^{rule.amount}"
        when = "EACH FLOOR" if not rule.every_ms else f"EVERY {rule.every_ms / 1000:g} SECONDS"
        return f"{mark} {when}"
    if rule.op == "squared":
        return "SQUARED EACH FLOOR" if rule.every_ms == 0 else f"SQUARED EVERY {rule.every_ms / 1000:g} SECONDS"
    if rule.op == "+":
        when = "PER FLOOR" if rule.every_ms == 0 else f"EVERY {rule.every_ms / 1000:g} SECONDS"
        return f"+{format_count(rule.amount)} {when}"
    mark = {"x": "×", "/": "÷"}[rule.op]
    when = "EACH FLOOR" if rule.every_ms == 0 else f"EVERY {rule.every_ms / 1000:g} SECONDS"
    return f"{mark}{rule.amount} {when}"


def formula_badge(count_rule: CountRule, damage: DamageRule) -> str:
    if damage.op == "fib":
        return f"FIBONACCI / {damage.per.upper()}"
    if damage.op == "tiers":
        return "POWER BY FLOOR"
    if damage.op in ("x", "+"):
        mark = "×" if damage.op == "x" else "+"
        return f"POWER {mark}{damage.amount} / {damage.per.upper()}"
    if count_rule.op != "keep":
        return badge(count_rule).replace("SECONDS", "SEC")
    return f"{damage.start} DAMAGE / HIT"


def live_name(count: int, label: str) -> str:
    word = label
    if label not in _FIXED_LABELS:
        if count == 1 and label.endswith("S"):
            word = label[:-1]
        elif count != 1 and not label.endswith("S"):
            word = label + "S"
    return f"{format_count(count)} {word}"


def hud_frame(race: Race, timeline: Timeline, race_ms: int, slowmo: float) -> HudFrame:
    order = timeline.order()
    winner_at = timeline.finish_ms(order[0])
    reveal_at = timeline.finish_ms(order[-1]) if race.natural_finish else winner_at
    card = _card(race, timeline, order) if race_ms >= reveal_at else None
    bubble = "" if race.natural_finish or card or not 0 <= race_ms < 4000 else "PICK A SIDE IN THE COMMENTS"
    n = race.floors.count
    lanes = tuple(
        _lane(race, timeline, number, race_ms, order)
        for number in range(1, len(race.lanes) + 1)
    )
    return HudFrame(
        title_lines(race),
        f"FIRST TO BREAK ALL {n} {race.floors.word} WINS.",
        race.chance,
        bubble,
        slowmo,
        lanes,
        card,
    )


def _lane(race: Race, timeline: Timeline, number: int, race_ms: int, order: tuple[int, ...]) -> LaneHud:
    spec = race.lanes[number - 1]
    lane = timeline.lanes[number - 1]
    count = lane.count_at(race_ms)
    broken = lane.floor_at(race_ms)
    total = len(lane.floor_hp)
    current = min(broken + 1, total)
    word = race.floors.word[:-1] if race.floors.word.endswith("S") else race.floors.word
    texts = []
    for floor, hp in enumerate(lane.floor_hp, start=1):
        if floor <= broken:
            texts.append("0")
        elif floor == broken + 1:
            texts.append(format_count(lane.hp_left_at(race_ms)))
        else:
            texts.append(format_count(hp))
    damage = lane.damage_per_hit_at(race_ms)
    rule_badge = badge(spec.count_rule)
    if spec.damage_rule != DamageRule() or damage != 1:
        detail = f"{format_count(damage)} DMG / HIT"
    else:
        detail = rule_badge if spec.count_rule.op != "keep" else "1 DMG / HIT"
    if race.natural_finish and spec.count_rule.op != "keep":
        detail = live_name(count, spec.label)
    place = None
    if race_ms >= lane.finish_ms:
        place = _ORDINALS[order.index(number)]
        if number != order[0]:
            place += f" +{format_seconds(timeline.gap_ms(order.index(number) + 1))} s"
    return LaneHud(
        live_name(count, spec.label),
        format_count(count),
        f"{word} {current}/{total}",
        rule_badge,
        detail,
        timeline.leader(race_ms) == number,
        tuple(texts),
        place,
        formula_badge(spec.count_rule, spec.damage_rule) if race.natural_finish else "",
    )


def _card(race: Race, timeline: Timeline, order: tuple[int, ...]) -> Card:
    number = order[0]
    spec = race.lanes[number - 1]
    count = timeline.lanes[number - 1].count_at(timeline.finish_ms(number))
    name = live_name(count, spec.label)
    verb = "WINS" if count == 1 else "WIN"
    gap = timeline.gap_ms(2)
    headline = f"{name} {verb}"
    if race.natural_finish:
        headline = f"{lane_color_name(spec.color, number).upper()} WINS"
    return Card(headline, f"BY {format_seconds(gap)} SECONDS", _subline(race, timeline, number))


def _subline(race: Race, timeline: Timeline, winner: int) -> str:
    if race.subline is not None:
        return race.subline
    spec = race.lanes[winner - 1]
    lane = timeline.lanes[winner - 1]
    count = lane.count_at(lane.finish_ms)
    options = [f"FINAL COUNT: {format_count(count)} {spec.label}", "SAME FLOORS. DIFFERENT RULES."]
    if spec.count == 1:
        options.insert(0, "IT STARTED WITH JUST 1 BALL!")
    return options[race.seed % len(options)]
