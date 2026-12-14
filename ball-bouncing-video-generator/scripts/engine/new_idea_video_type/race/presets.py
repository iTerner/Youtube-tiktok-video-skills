"""Build races from presets, race files, and inline lane strings."""

from __future__ import annotations

import json
import tomllib
from dataclasses import replace
from pathlib import Path

from new_idea_video_type.race.rules import (
    DamageRule,
    RaceError,
    format_count_rule,
    format_damage_rule,
    format_hp,
    parse_count_rule,
    parse_damage_rule,
    parse_hp,
    parse_int,
)
from new_idea_video_type.race.spec import FloorPlan, Lane, Race, validate

PRESET_DIR = Path(__file__).resolve().parent.parent / "presets"
IDEA_DIR = Path(__file__).resolve().parent.parent / "ideas"
MORE_DIR = Path(__file__).resolve().parent.parent / "more_ideas"
WIDE_DIR = Path(__file__).resolve().parent.parent / "wide_ideas"
DEFAULT_FLOORS = 12
DEFAULT_HP = "10 x5"
_RACE_KEYS = {
    "name", "title", "chance", "caption", "subline", "winner", "length", "slowmo",
    "min_trailing", "seed", "period_ms", "natural_finish", "floors", "lane",
}
_FLOOR_KEYS = {"count", "hp", "last", "tune", "word"}
_LANE_KEYS = {"label", "count", "shape", "color", "rule", "damage", "tune", "delay_ms", "last_hp"}
_LANE_SETTINGS = {"shape": "shape", "color": "color", "tune": "tune", "delay": "delay_ms"}
_INT64 = 2**63 - 1


def list_presets() -> tuple[str, ...]:
    return tuple(sorted(path.stem for path in PRESET_DIR.glob("*.toml")))


def load_preset(name: str) -> Race:
    path = PRESET_DIR / f"{name}.toml"
    if not path.is_file():
        raise RaceError(f"unknown preset {name!r} (valid: {', '.join(list_presets())})")
    return load_file(path)


def list_ideas() -> tuple[str, ...]:
    """Races that batch --all does not render."""
    return tuple(sorted(path.stem for path in IDEA_DIR.glob("*.toml")))


def load_idea(name: str) -> Race:
    path = IDEA_DIR / f"{name}.toml"
    if not path.is_file():
        raise RaceError(f"unknown idea {name!r} (valid: {', '.join(list_ideas())})")
    return load_file(path)


def list_more() -> tuple[str, ...]:
    """Races that batch --more renders, in filename order. Not part of --all or --ideas."""
    return tuple(sorted(path.stem for path in MORE_DIR.glob("*.toml")))


def load_more(name: str) -> Race:
    path = MORE_DIR / f"{name}.toml"
    if not path.is_file():
        raise RaceError(f"unknown extra race {name!r} (valid: {', '.join(list_more())})")
    return load_file(path)


def list_wide() -> tuple[str, ...]:
    """Races that batch --wide renders, in filename order. Not part of --all, --ideas, or --more."""
    return tuple(sorted(path.stem for path in WIDE_DIR.glob("*.toml")))


def load_wide(name: str) -> Race:
    path = WIDE_DIR / f"{name}.toml"
    if not path.is_file():
        raise RaceError(f"unknown wide race {name!r} (valid: {', '.join(list_wide())})")
    return load_file(path)


def load_file(path: Path) -> Race:
    path = Path(path)
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise RaceError(f"no race file at {path}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise RaceError(f"{path}: {exc}") from exc
    return race_from_dict(data, path.stem)


def race_from_dict(data: dict, name: str) -> Race:
    _check_keys(data, _RACE_KEYS, "race")
    lanes = tuple(
        _lane_from(item, number) for number, item in enumerate(data.get("lane", []), start=1)
    )
    title = data.get("title")
    race = Race(
        name=data.get("name", name),
        lanes=lanes,
        floors=_floors_from(data.get("floors", {})),
        winner=_winner(data.get("winner", "random")),
        length_s=float(data.get("length", 60)),
        slowmo_s=float(data.get("slowmo", 6)),
        min_trailing=float(data.get("min_trailing", 0.6)),
        title=tuple(title) if title is not None else None,
        chance=data.get("chance", ""),
        caption=data.get("caption", ""),
        subline=data.get("subline"),
        seed=int(data.get("seed", 0)),
        period_ms=int(data.get("period_ms", 0)),
        natural_finish=data.get("natural_finish", False),
    )
    return validate(race)


def lane_from_string(text: str, number: int = 1) -> Lane:
    tokens = text.split()
    if len(tokens) < 2:
        raise RaceError(
            f'lane {number}: {text!r} needs at least a count and a label, like "1 ball x10/floor"'
        )
    item: dict = {"count": tokens[0], "label": tokens[1]}
    rest = tokens[2:]
    while rest:
        token = rest.pop(0)
        if token.lower() == "dmg":
            words = ["dmg"]
            while rest and "=" not in rest[0]:
                words.append(rest.pop(0))
            item["damage"] = " ".join(words)
        elif "=" in token:
            key, _, value = token.partition("=")
            field = _LANE_SETTINGS.get(key.lower())
            if field is None:
                raise RaceError(
                    f"lane {number}: unknown setting {key.lower()!r} in {text!r} "
                    "(expected shape=, color=, tune=, delay=)"
                )
            item[field] = parse_int(value) if field == "delay_ms" else value.lower()
        elif "rule" in item:
            raise RaceError(
                f"lane {number}: two count rules in {text!r} ({item['rule']!r} and {token!r})"
            )
        else:
            item["rule"] = token
    return _lane_from(item, number)


def race_from_lanes(texts: list[str], name: str = "custom") -> Race:
    lanes = tuple(lane_from_string(text, number) for number, text in enumerate(texts, start=1))
    start, factor, listed = parse_hp(DEFAULT_HP)
    return validate(Race(name, lanes, FloorPlan(DEFAULT_FLOORS, start, factor, listed)))


def with_overrides(
    race: Race,
    *,
    winner: str | None = None,
    length: float | None = None,
    slowmo: float | None = None,
    floors: int | None = None,
    hp: str | None = None,
    tune: list[str] | tuple[str, ...] = (),
    seed: int | None = None,
    title: str | None = None,
    chance: str | None = None,
    caption: str | None = None,
    subline: str | None = None,
) -> Race:
    changes: dict = {}
    if winner is not None:
        changes["winner"] = _winner(winner)
    if length is not None:
        changes["length_s"] = float(length)
    if slowmo is not None:
        changes["slowmo_s"] = float(slowmo)
    if seed is not None:
        changes["seed"] = seed
    if title is not None:
        changes["title"] = tuple(part.strip() for part in title.split("|"))
    if chance is not None:
        changes["chance"] = chance
    if caption is not None:
        changes["caption"] = caption
    if subline is not None:
        changes["subline"] = subline
    plan = race.floors
    if floors is not None or hp is not None:
        plan = _replan(plan, floors, hp)
        changes["floors"] = plan
    if tune:
        changes.update(_retune(race, plan, tune))
    if not changes:
        return race
    presentation = {"title", "chance", "caption", "subline", "seed", "slowmo_s"}
    if race.natural_finish and changes.keys() <= presentation:
        return validate(replace(race, **changes))
    return validate(replace(race, period_ms=0, **changes))


def race_to_dict(race: Race) -> dict:
    plan = race.floors
    data: dict = {"name": race.name}
    if race.title is not None:
        data["title"] = list(race.title)
    if race.chance:
        data["chance"] = race.chance
    if race.caption:
        data["caption"] = race.caption
    if race.subline is not None:
        data["subline"] = race.subline
    data["winner"] = race.winner or "random"
    data["length"] = race.length_s
    data["slowmo"] = race.slowmo_s
    data["min_trailing"] = race.min_trailing
    data["seed"] = race.seed
    if race.period_ms:
        data["period_ms"] = race.period_ms
    if race.natural_finish:
        data["natural_finish"] = True
    floors: dict = {
        "count": plan.count,
        "hp": list(plan.listed) if plan.listed else format_hp(plan.start, plan.factor, ()),
        "word": plan.word,
    }
    if plan.last:
        floors["last"] = plan.last
    if plan.tune:
        floors["tune"] = plan.tune
    data["floors"] = floors
    data["lane"] = [_lane_to_dict(lane) for lane in race.lanes]
    return data


def race_to_toml(race: Race) -> str:
    data = race_to_dict(race)
    lines = [f"{key} = {_toml_value(value)}" for key, value in data.items() if key not in ("floors", "lane")]
    lines += ["", "[floors]"] + [f"{key} = {_toml_value(value)}" for key, value in data["floors"].items()]
    for lane in data["lane"]:
        lines += ["", "[[lane]]"] + [f"{key} = {_toml_value(value)}" for key, value in lane.items()]
    return "\n".join(lines) + "\n"


def describe(race: Race) -> str:
    def lane_text(lane: Lane) -> str:
        rules = [format_count_rule(lane.count_rule)]
        if lane.damage_rule != DamageRule():
            rules.append(format_damage_rule(lane.damage_rule))
        return f"{lane.name} ({', '.join(rules)})"

    winner = f"lane {race.winner}" if race.winner else "random"
    lanes = " vs ".join(lane_text(lane) for lane in race.lanes)
    return (
        f"{lanes}; {race.floors.count} {race.floors.word.lower()}; winner {winner}; "
        f"{race.length_s:g} s + {race.slowmo_s:g} s slow motion"
    )


def _check_keys(table: dict, allowed: set[str], where: str) -> None:
    for key in table:
        if key not in allowed:
            raise RaceError(f"{where}: unknown key {key!r} (expected {', '.join(sorted(allowed))})")


def _winner(value) -> int:
    if isinstance(value, int):
        return value
    text = str(value).strip().lower()
    if text == "random":
        return 0
    if text.isdigit():
        return int(text)
    raise RaceError(f"winner must be a lane number or random, got {value!r}")


def _floors_from(table: dict) -> FloorPlan:
    _check_keys(table, _FLOOR_KEYS, "floors")
    hp = table.get("hp", DEFAULT_HP)
    if isinstance(hp, list):
        start, factor, listed = 0, 0, tuple(parse_int(str(value)) for value in hp)
    else:
        start, factor, listed = parse_hp(str(hp))
    count = int(table.get("count", len(listed) or DEFAULT_FLOORS))
    return FloorPlan(
        count,
        start,
        factor,
        listed,
        parse_int(str(table.get("last", 0))),
        table.get("tune", ""),
        table.get("word", "FLOORS"),
    )


def _lane_from(item: dict, number: int) -> Lane:
    _check_keys(item, _LANE_KEYS, f"lane {number}")
    return Lane(
        label=str(item.get("label", "BALLS")).upper(),
        count=parse_int(str(item.get("count", 1))),
        shape=item.get("shape", "circle"),
        color=item.get("color", ""),
        count_rule=parse_count_rule(item.get("rule", "unchanged")),
        damage_rule=parse_damage_rule(item.get("damage", "dmg 1")),
        tune=item.get("tune", ""),
        delay_ms=int(item.get("delay_ms", 0)),
        last_hp=parse_int(str(item.get("last_hp", 0))),
    )


def _lane_to_dict(lane: Lane) -> dict:
    item: dict = {"label": lane.label, "count": lane.count, "shape": lane.shape}
    if lane.color:
        item["color"] = lane.color
    item["rule"] = format_count_rule(lane.count_rule)
    item["damage"] = format_damage_rule(lane.damage_rule)
    if lane.tune:
        item["tune"] = lane.tune
    if lane.delay_ms:
        item["delay_ms"] = lane.delay_ms
    if lane.last_hp:
        item["last_hp"] = lane.last_hp
    return item


def _replan(plan: FloorPlan, floors: int | None, hp: str | None) -> FloorPlan:
    if hp is not None:
        start, factor, listed = parse_hp(hp)
    elif plan.listed:
        raise RaceError(
            "--floors changes the floor count, but this race lists every floor's HP; pass --hp too"
        )
    else:
        start, factor, listed = plan.start, plan.factor, ()
    count = floors if floors is not None else (len(listed) or plan.count)
    return replace(plan, count=count, start=start, factor=factor, listed=listed, last=0)


def _retune(race: Race, plan: FloorPlan, knobs) -> dict:
    lanes = [replace(lane, tune="") for lane in race.lanes]
    plan = replace(plan, tune="")
    for knob in knobs:
        target, _, kind = knob.partition(".")
        number = target[4:]
        if target == "hp":
            plan = replace(plan, tune=kind)
        elif target.startswith("lane") and number.isdigit() and 1 <= int(number) <= len(lanes):
            lanes[int(number) - 1] = replace(lanes[int(number) - 1], tune=kind)
        else:
            raise RaceError(
                f"unknown knob {knob!r} (expected laneN.count, laneN.rule, hp.base, or hp.last)"
            )
    return {"lanes": tuple(lanes), "floors": plan}


def _toml_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value) if value <= _INT64 else f'"{value}"'
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    return json.dumps(value, ensure_ascii=False)
