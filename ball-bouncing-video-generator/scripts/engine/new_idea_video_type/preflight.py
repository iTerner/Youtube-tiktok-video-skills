"""Editorial checks on the exact playback clock, shared by preview and export."""
from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile

from new_idea_video_type.race.rules import RaceError, format_count_rule, format_damage_rule
from new_idea_video_type.race.spec import COLORS, Race
from new_idea_video_type.show.timemap import TimeMap

MAX_RENDER_FLOORS = 12


def check_design(race: Race) -> None:
    if not race.natural_finish or not 5 <= race.floors.count <= MAX_RENDER_FLOORS:
        raise RaceError("Use natural_finish with 5–12 shared floors.")
    for floor, hp in enumerate(race.floors.hp(), 1):
        if hp <= 0 or len(str(hp).rstrip("0")) != 1:
            raise RaceError(f"Floor {floor} starts at {hp} HP. Use one significant digit "
                            "(500, 1000, 20000, 1000000000000, etc.) and re-solve the race.")
    for number, (lane, color) in enumerate(zip(race.lanes, COLORS), 1):
        if lane.count_rule.op in ("squared", "^") and lane.count == 1:
            raise RaceError(f"Lane {number} needs more than one ball for power growth.")
        if lane.color and lane.color != color:
            raise RaceError(f"Lane {number} must be {color}. Order is blue, orange, green, pink.")
        if len(str(lane.count).rstrip("0")) != 1:
            raise RaceError(f"Lane {number} starts with {lane.count}. Use one significant digit "
                            "(1, 10, 50, 100, 500, 1000, etc.) and adjust shared HP or period.")


def analyze(race, timeline, clock: TimeMap) -> dict:
    check_design(race)
    total = clock.n_frames()
    if not 60 < total / clock.fps <= 65:
        raise RaceError("Export must be just over 60 seconds. Aim for 61–63.")
    colors = COLORS[:len(race.lanes)]
    winner = timeline.order()[0] - 1
    finishes = [None] * len(colors)
    changes = []
    behind = 0
    deficit = 0.0
    leader = None
    for frame in range(total):
        ms = clock.race_ms(frame)
        for i, lane in enumerate(timeline.lanes):
            if finishes[i] is None and ms >= lane.finish_ms:
                finishes[i] = frame
        if finishes[winner] is not None and frame > finishes[winner]:
            if None not in finishes:
                break
            continue
        progress = [lane.progress(ms) for lane in timeline.lanes]
        best = max(progress)
        deficit = max(deficit, best - progress[winner])
        behind += progress[winner] < best
        owner = progress.index(best)
        # During a tie keep the previous leader until someone pulls ahead.
        if progress.count(best) != 1 or owner == leader:
            continue
        changes.append(dict(frame=frame, playback_s=round(frame / clock.fps, 4),
                            race_s=ms / 1000, floor=min(race.floors.count, int(best) + 1),
                            previous=colors[leader] if leader is not None else None,
                            leader=colors[owner]))
        leader = owner
    if None in finishes or len(set(finishes)) != len(colors):
        raise RaceError("All placements must appear on separate video frames.")
    first = min(finishes)
    spread = (max(finishes) - first) / clock.fps
    if spread > 0.30:
        raise RaceError("A lane finishes more than 0.30 seconds behind on screen.")
    last = changes[-1] if len(changes) > 1 else None
    remaining = (first - last["frame"]) / clock.fps if last else None
    trailing = round(100 * behind / max(1, first), 2)
    # Race attributes, not estimates of audience response.
    kind = "wire-to-wire"
    if last:
        kind = "lead change"
        if trailing >= 50 and deficit >= 0.5 and remaining <= 5:
            kind = "late comeback"
        elif len(changes) >= 3:
            kind = "multiple lead changes"
    settings = []
    for i, lane in enumerate(race.lanes):
        settings.append(dict(color=colors[i], start=lane.count,
                             count_increment=format_count_rule(lane.count_rule),
                             hit_power=format_damage_rule(lane.damage_rule),
                             finish_frame=finishes[i], finish_s=round(finishes[i] / clock.fps, 4),
                             gap_s=round((finishes[i] - first) / clock.fps, 4)))
    return dict(race=race.name, lanes=len(colors), floors=race.floors.count,
                floor_hp=list(race.floors.hp()), period_ms=timeline.period_ms,
                base_duration_s=timeline.end_ms / 1000, playback_s=round(total / clock.fps, 4),
                fps=clock.fps, frames=total, slowmo_s=clock.slowmo_s, settings=settings,
                winner=colors[winner], lead_history=changes, finish_spread_s=round(spread, 4),
                comeback=dict(pattern=kind, winner_trailing_pct=trailing,
                              max_deficit_floors=round(deficit, 3), final_overtake=last,
                              seconds_before_finish=round(remaining, 4) if last else None))


def save_analysis(directory: Path, data: dict) -> Path:
    """Do not start expensive work if the complete report cannot be persisted."""
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / (data["race"] + ".preflight.json")
    if target.parent != directory or "/" in data["race"] or "\\" in data["race"]:
        raise RaceError("Use a simple race name without a path.")
    fd, filename = tempfile.mkstemp(dir=directory, suffix=".tmp")
    tmp = Path(filename)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)
    return target
