"""Drawn count, shaft capacity, visual radius, the weight label, scripted bounces, who is alive, and the capacity simulation."""

import hashlib
import json
import math
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from numba import njit

from new_idea_video_type.race.numbers import format_count
from new_idea_video_type.race.solve import fall_ms
from new_idea_video_type.race.timeline import FEW_BALLS, LaneTimeline, Stretch
from new_idea_video_type.show.layout import INNER_BOTTOM, INNER_TOP, center_x, floor_y, inner_box, rail_box

SHAFT_FULL = 200
HERO_RADIUS = 34.0
PELLET_RADIUS = 3.1
MAX_RADIUS = 70.0

# Today's pile constants. The capacity kernel compiles against these globals.
PILE_SEED = 20261115
PILE_HZ = 240
PILE_STORE_HZ = 30
PILE_G = 2600.0
PILE_AIR = 0.15
PILE_E_BALL = 1.0
PILE_E_SETTLE = 0.35
PILE_E_WALL = 0.85
PILE_E_FLOOR = 0.9
PILE_KICK_MIN = 500.0
PILE_KICK_MAX = 1100.0
PILE_KICK_SHARE = 0.25
PILE_PUSH = 0.8
PILE_STACK_BIAS = 0.35
PILE_PASSES = 1
PILE_R_LARGE = 2.0
PILE_R_SMALL = 1.7
PILE_SMALL_SHARE = 0.3
PILE_GAP = 0.05
PILE_TOP_GAP = 8.0

_FLOOR_SETTLE = 0
_FLOOR_BOUNCE = 1
_FLOOR_KICK = 2

CROWD_SIM_VERSION = 2
# Hero bursts are drawn while age < 0.75. The schedule test samples 300 ms
# after a birth, so the list has to outlast the plan note of 200 ms.
BIRTH_WINDOW_S = 0.75
POUR_PAST = 220.0
_DEFAULT_CACHE = Path(__file__).resolve().parent.parent / "output" / ".cache"
_MEMORY: dict[str, tuple] = {}


def shaft_cap(box: tuple[int, int, int, int], n_floors: int) -> int:
    ix0, iy0, ix1, _iy1 = inner_box(box)
    floor = float(floor_y(1, n_floors))
    d = 2.0 * PILE_R_LARGE + PILE_GAP
    row_h = d * math.sqrt(3.0) / 2.0
    n = 0
    y = floor - PILE_R_LARGE
    row = 0
    while y - PILE_R_LARGE >= iy0 + PILE_TOP_GAP:
        x = ix0 + PILE_R_LARGE + (d * 0.5 if row % 2 else 0.0)
        while x <= ix1 - PILE_R_LARGE + 1e-6:
            n += 1
            x += d
        y -= row_h
        row += 1
    return n


def drawn_count(n: int, cap: int, n_max: int) -> int:
    n = max(0, int(n))
    if n <= SHAFT_FULL:
        return n
    if cap <= SHAFT_FULL or n_max <= SHAFT_FULL:
        return min(n, cap)
    span = math.log10(n_max / SHAFT_FULL)
    if span <= 0:
        return min(n, cap)
    value = SHAFT_FULL + (cap - SHAFT_FULL) * math.log10(n / SHAFT_FULL) / span
    return int(min(cap, max(SHAFT_FULL, int(value + 0.5))))


def ball_radius(drawn: int, damage: int, per_floor: bool) -> float:
    n = max(1, int(drawn))
    if n >= SHAFT_FULL:
        radius = PELLET_RADIUS
    else:
        radius = HERO_RADIUS * (PELLET_RADIUS / HERO_RADIUS) ** (math.log(n) / math.log(SHAFT_FULL))
    if per_floor and damage > 1:
        radius *= 1.0 + 0.45 * math.log10(damage)
    return min(MAX_RADIUS, radius)


def weight_label(damage: int) -> str:
    if damage == 1:
        return ""
    return format_count(damage)


FADE_S = 0.3

_DRIFT = {
    "circle": 92.0,
    "boulder": 80.0,
    "bullet": 100.0,
}


@dataclass(frozen=True)
class Crowd:
    kind: str  # "scripted" or "sim"
    xs: np.ndarray  # float64, alive balls only
    ys: np.ndarray
    sxs: np.ndarray  # squash, 1 when the sim does not squash
    sys: np.ndarray
    alpha: np.ndarray  # 1, or fading toward 0
    radius: float  # visual radius
    damage: int
    per_floor: bool
    shape: str
    births: tuple[tuple[float, float, float], ...]  # (x, y, age_s); empty for scripted
    compact: bool = True  # False only for a pellet sim: every cap slot, dead ones parked


def column_x(index: int, n: int, box: tuple[int, int, int, int], radius: float) -> float:
    if n <= 1:
        return 0.0
    ix0, _iy0, ix1, _iy1 = inner_box(box)
    span = max(0.0, (ix1 - ix0) - 2.0 * radius)
    return (index + 0.5) / n * span - span / 2.0


def _drift(shape: str) -> float:
    return _DRIFT.get(shape, 92.0)


def _zeros() -> np.ndarray:
    return np.zeros(0, dtype=np.float64)


def _empty_crowd(shape: str) -> Crowd:
    return Crowd(
        "scripted",
        _zeros(),
        _zeros(),
        _zeros(),
        _zeros(),
        _zeros(),
        0.0,
        1,
        False,
        shape,
        (),
    )


# Short hops (the crack rattle) cannot fly higher than this gravity allows.
BALL_G_CAP = 6000.0
APEX_GAP = 6.0
SQUASH = 0.24
SQUASH_S = 0.05
SQUASH_PRE_S = 0.012
DRIFT_SPEED = 62.0
BLEND_S = 0.5
SETTLE_V0 = 420.0
SETTLE_G = 3200.0
SETTLE_E = 0.42
SETTLE_DECAY = 1.6


@dataclass(frozen=True)
class BallPose:
    x: float
    y: float
    sx: float
    sy: float
    vy: float


def contact_y(floor: int, half_h: float, n_floors: int) -> float:
    return floor_y(floor, n_floors) - half_h


def apex_y(half_h: float) -> float:
    return INNER_TOP + half_h + APEX_GAP


def rest_y(half_h: float) -> float:
    return INNER_BOTTOM - half_h


def arc(tau: float, span: float, y0: float, y1: float, ytop: float) -> tuple[float, float]:
    """Gravity arc from y0 to y1 over `span`, peaking at ytop or lower for short hops.

    Both halves share one gravity, so the ball decelerates into the apex and
    accelerates out of it. Returns (y, vy) with y growing downward.
    """
    if span <= 0:
        return y1, 0.0
    hop = BALL_G_CAP * span * span / 8.0
    ya = max(ytop, min(y0, y1) - hop)
    a = math.sqrt(max(y0 - ya, 0.0))
    b = math.sqrt(max(y1 - ya, 0.0))
    if a + b <= 0:
        return y0, 0.0
    ta = span * a / (a + b)
    if tau < ta and ta > 0:
        u = (ta - tau) / ta
        return ya + (y0 - ya) * u * u, -2.0 * (y0 - ya) * u / ta
    tb = span - ta
    if tb <= 0:
        return y1, 0.0
    u = (tau - ta) / tb
    return ya + (y1 - ya) * u * u, 2.0 * (y1 - ya) * u / tb


def _settle_landings(y0: float, y1: float) -> list[tuple[float, float]]:
    """(time after the last hit, landing speed) for the punch-through and its bounces."""
    d = max(y1 - y0, 0.0)
    t1 = (-SETTLE_V0 + math.sqrt(SETTLE_V0**2 + 2 * SETTLE_G * d)) / SETTLE_G
    v = SETTLE_V0 + SETTLE_G * t1
    out = [(t1, v)]
    clock = t1
    v *= SETTLE_E
    while v > 40.0:
        clock += 2 * v / SETTLE_G
        out.append((clock, v))
        v *= SETTLE_E
    return out


def settle(tau: float, y0: float, y1: float) -> tuple[float, float]:
    """After the last floor: punch through, drop to the shaft bottom, bounce out."""
    d = max(y1 - y0, 0.0)
    t1 = (-SETTLE_V0 + math.sqrt(SETTLE_V0**2 + 2 * SETTLE_G * d)) / SETTLE_G
    if tau < t1:
        return y0 + SETTLE_V0 * tau + 0.5 * SETTLE_G * tau * tau, SETTLE_V0 + SETTLE_G * tau
    tau -= t1
    v = (SETTLE_V0 + SETTLE_G * t1) * SETTLE_E
    while v > 40.0:
        dur = 2 * v / SETTLE_G
        if tau < dur:
            return y1 - (v * tau - 0.5 * SETTLE_G * tau * tau), -(v - SETTLE_G * tau)
        tau -= dur
        v *= SETTLE_E
    return y1, 0.0


def _center_y(
    t: float, knots: tuple[tuple[float, int], ...], half_h: float, n_floors: int
) -> tuple[float, float]:
    """Center y and vertical speed along one contact list. y grows downward."""
    last_t, last_floor = knots[-1]
    if t >= last_t:
        return settle(t - last_t, contact_y(last_floor, half_h, n_floors), rest_y(half_h))
    ytop = apex_y(half_h)
    for (t0, f0), (t1, f1) in zip(knots, knots[1:]):
        if t0 <= t < t1:
            return arc(
                t - t0,
                t1 - t0,
                contact_y(f0, half_h, n_floors),
                contact_y(f1, half_h, n_floors),
                ytop,
            )
    return contact_y(1, half_h, n_floors), 0.0


def _travel(t: float, last_t: float, speed: float) -> float:
    """Sideways distance at `speed`. It coasts to a stop after the last contact."""
    if t <= last_t:
        return speed * t
    tau = t - last_t
    return speed * (last_t + (1.0 - math.exp(-SETTLE_DECAY * tau)) / SETTLE_DECAY)


def _fold(s: float, amp: float) -> float:
    """Distance `s` reflected between -amp and +amp, as if bouncing off two walls."""
    if amp <= 0:
        return 0.0
    s = (s + amp) % (4 * amp)
    offset = s if s < 2 * amp else 4 * amp - s
    return offset - amp


def _drift_x(t: float, last_t: float, center: float, amp: float) -> float:
    """Slow side drift with elastic wall reflections. It coasts to a stop after the finish."""
    return center + _fold(_travel(t, last_t, DRIFT_SPEED), amp)


def _contacts(
    knots: tuple[tuple[float, int], ...], half_h: float, n_floors: int
) -> tuple[tuple[float, float], ...]:
    """(time, strength 0..1) for every floor touch, including the settle bounces."""
    out = [(t, 1.0) for t, _floor in knots[1:]]
    last_t, last_floor = knots[-1]
    landings = _settle_landings(contact_y(last_floor, half_h, n_floors), rest_y(half_h))
    top = landings[0][1]
    for tau, speed in landings:
        out.append((last_t + tau, min(1.0, speed / top)))
    return tuple(out)


def _squash(t: float, contacts: tuple[tuple[float, float], ...]) -> float:
    """Flattening at contact. It starts at the touch and recovers over ~0.1 s."""
    best = 0.0
    for tc, strength in contacts:
        dt = t - tc
        sigma = SQUASH_S if dt >= 0 else SQUASH_PRE_S
        if abs(dt) < 4 * sigma:
            best = max(best, SQUASH * strength * math.exp(-((dt / sigma) ** 2)))
    return best


def _n_floors(knots: tuple[tuple[float, int], ...]) -> int:
    return max(floor for _time, floor in knots)


def pose_at(
    t: float,
    knots: tuple[tuple[float, int], ...],
    half_h: float,
    center: float,
    drift: float,
    n_floors: int | None = None,
) -> BallPose:
    """Kinematic center, squash scales, and drift. `center` is the shaft x.

    `n_floors` is the lane's real floor count. A ball's own knots can stop
    before the last floor once the count becomes a crowd, and the floor lines
    still span the whole shaft.
    """
    if n_floors is None:
        n_floors = _n_floors(knots)
    y, vy = _center_y(t, knots, half_h, n_floors)
    s = _squash(t, _contacts(knots, half_h, n_floors))
    stretch = min(0.14, abs(vy) / 9000.0) * (1.0 - s / SQUASH)
    sy = (1.0 - s) * (1.0 + stretch)
    sx = (1.0 + 0.85 * s) / (1.0 + stretch * 0.6)
    if sy < 1.0:
        y += half_h * (1.0 - sy)
    x = _drift_x(t, knots[-1][0], center, drift)
    return BallPose(x=x, y=y, sx=sx, sy=sy, vy=vy)


def hero_knots(lane: LaneTimeline) -> tuple[tuple[float, int], ...]:
    period = lane.period_ms
    first = lane.stretches[0].start_ms if lane.stretches else 0
    start = max(0, first - fall_ms(period)) / 1000
    seen: dict[int, int] = {}
    for stretch in lane.stretches:
        if stretch.count <= 32:
            for stamp in stretch.hit_times(stretch.start_ms, stretch.end_ms + 1):
                seen[stamp] = stretch.floor
    for floor, stamp in enumerate(lane.breaks_ms, start=1):
        seen.setdefault(stamp, floor)
    knots = [(start, 1)]
    knots += [(stamp / 1000, seen[stamp]) for stamp in sorted(seen)]
    return tuple(knots)


def scripted_knots(lane: LaneTimeline, index: int) -> tuple[tuple[float, int], ...]:
    """The launch, every own hit, and one more landing if the lane goes on without it."""
    knots = list(hit_knots(lane, index))
    if len(knots) < 2:
        return tuple(knots)
    # The lane can go on without this ball's hits (a crowd, or fewer balls).
    # Keep it bouncing on the live floor until it is no longer drawn, instead of
    # settling through the floors before the finish.
    n_floors = len(lane.floor_hp)
    finish_s = lane.finish_ms / 1000.0
    gone_s = _scripted_until_ms(lane, index, knots[-1][0]) / 1000.0
    step_s = lane.period_ms / 1000.0
    t = knots[-1][0]
    while t < finish_s and t < gone_s:
        t = min(t + step_s, finish_s)
        floor = min(lane.floor_at(int(round(t * 1000.0)) - 1) + 1, n_floors)
        knots.append((t, floor))
    return tuple(knots)


def _scripted_until_ms(lane: LaneTimeline, index: int, after_s: float) -> int:
    """First count change after `after_s` that stops drawing this ball as scripted."""
    for stamp, count in zip(lane.count_ms, lane.counts):
        if stamp > after_s * 1000.0 and (count > FEW_BALLS or count <= index):
            return int(stamp)
    return int(lane.finish_ms)


def hit_knots(lane: LaneTimeline, index: int) -> tuple[tuple[float, int], ...]:
    """The launch, then (time, floor) of every hit this ball makes."""
    few = [stretch for stretch in lane.stretches if stretch.count <= FEW_BALLS]
    if index == 0 and all(stretch.count == 1 for stretch in few):
        return hero_knots(lane)
    knots: list[tuple[float, int]] = []
    for stretch in few:
        if index >= stretch.count:
            continue
        times = stretch.hit_times(stretch.start_ms, stretch.end_ms + 1)
        for k, stamp in enumerate(times, start=1):
            if (k - 1) % stretch.count != index:
                continue
            if not knots:
                born = birth_ms(lane, index)
                if born:
                    knots.append((born / 1000.0, lane.floor_at(born - 1) + 1))
                else:
                    launch_ms = max(0, stamp - fall_ms(stretch.period_ms))
                    knots.append((launch_ms / 1000.0, stretch.floor))
            knots.append((stamp / 1000.0, stretch.floor))
    return tuple(knots)


def birth_ms(lane: LaneTimeline, index: int) -> int:
    """When ball `index` first exists. 0 for a ball that is there from the start."""
    for stamp, count in zip(lane.count_ms, lane.counts):
        if count > index:
            return int(stamp)
    return int(lane.finish_ms)


def ball_x(
    lane: LaneTimeline,
    index: int,
    count: int,
    t: float,
    knots: tuple[tuple[float, int], ...],
    box: tuple[int, int, int, int],
    radius: float,
    drift: float,
) -> float:
    """Center x of scripted ball `index` of `count`, always inside the shaft walls.

    One ball travels rail to rail. Several balls each wander at their own speed
    and reflect off the walls. When the count changes, a new ball leaves from
    ball 0's spot and an existing ball eases from its old path to its new one.
    """
    own = _wander_x(index, count, t, knots, box, radius, drift, len(lane.floor_hp))
    ms = int(round(t * 1000.0))
    change = max((int(stamp) for stamp in lane.count_ms if 0 < stamp <= ms), default=0)
    if not change:
        return own
    before = int(lane.count_at(change - 1))
    if before > FEW_BALLS or before == count:
        return own
    start = change / 1000.0
    if index < before:
        blend_s = BLEND_S
        old = _wander_x(index, before, t, knots, box, radius, drift, len(lane.floor_hp))
    else:
        landing = next((when for when, _floor in knots if when > start), start + BLEND_S)
        blend_s = landing - start
        old = ball_x(lane, 0, before, start, scripted_knots(lane, 0), box, radius, drift)
    u = (t - start) / max(blend_s, 1e-6)
    if u >= 1.0:
        return own
    u = max(0.0, u)
    # A burst leaves fast and slows down; a path change eases in and out.
    weight = 1.0 - (1.0 - u) ** 2 if index >= before else u * u * (3.0 - 2.0 * u)
    return old + (own - old) * weight


def _wander_x(
    index: int,
    count: int,
    t: float,
    knots: tuple[tuple[float, int], ...],
    box: tuple[int, int, int, int],
    radius: float,
    drift: float,
    n_floors: int | None = None,
) -> float:
    ix0, _iy0, ix1, _iy1 = inner_box(box)
    room = max(0.0, (ix1 - ix0) / 2.0 - radius * (1.0 + 0.85 * SQUASH))
    center = float(center_x(box))
    last_t = knots[-1][0] if knots else 0.0
    if count <= 1 and drift > 0 and knots:
        # Keep the turn times stable as the ball grows. Scale the path to
        # the current sprite width, including squash on floor contact.
        left, _, right, _ = rail_box(box)
        pose = pose_at(t, knots, radius, center, drift, n_floors)
        phase = (pose.x - center) / drift
        reach = max(0.0, (right - left) * 0.5 - radius * pose.sx)
        return (left + right) * 0.5 + phase * reach
    if count <= 1:
        return center
    spread = 0.55 + 0.9 * ((index * 0.6180339887) % 1.0)
    speed = DRIFT_SPEED * spread * (1.0 if index % 2 == 0 else -1.0)
    return center + _fold(column_x(index, count, box, radius) + _travel(t, last_t, speed), room)


def _current_few(lane: LaneTimeline, ms: int) -> tuple[Stretch, Stretch | None] | None:
    """The <=32 stretch covering ms, and the <=32 stretch before it."""
    current_at = None
    for i, stretch in enumerate(lane.stretches):
        if stretch.count > FEW_BALLS:
            continue
        if stretch.start_ms <= ms <= stretch.end_ms:
            current_at = i
    if current_at is None:
        return None
    previous = None
    for stretch in lane.stretches[:current_at]:
        if stretch.count <= FEW_BALLS:
            previous = stretch
    return lane.stretches[current_at], previous


def _column(values: list[float]) -> np.ndarray:
    return np.asarray(values, dtype=np.float64)


def scripted_balls(
    lane: LaneTimeline,
    box: tuple[int, int, int, int],
    t: float,
    shape: str,
) -> Crowd:
    ms = int(round(t * 1000))
    n = lane.count_at(ms)
    if n > FEW_BALLS or n < 1:
        return _empty_crowd(shape)
    damage = lane.damage_per_hit_at(ms)
    per_floor = lane.damage_rule.per == "floor" and lane.damage_rule.op != "const"
    radius = ball_radius(n, damage, per_floor)
    drift = _drift(shape)
    center = center_x(box)
    xs: list[float] = []
    ys: list[float] = []
    sxs: list[float] = []
    sys_scale: list[float] = []
    alpha: list[float] = []

    def add(index: int, count: int, when: float, fade: float) -> None:
        knots = scripted_knots(lane, index)
        if not knots:
            return
        pose = pose_at(when, knots, radius, center, drift, len(lane.floor_hp))
        xs.append(ball_x(lane, index, count, when, knots, box, radius, drift))
        ys.append(pose.y)
        sxs.append(pose.sx)
        sys_scale.append(pose.sy)
        alpha.append(fade)

    for index in range(n):
        add(index, n, t, 1.0)

    covered = _current_few(lane, ms)
    if covered is not None:
        current, previous = covered
        age = t - current.start_ms / 1000.0
        if previous is not None and 0.0 <= age < FADE_S:
            fade = 1.0 - age / FADE_S
            held = current.start_ms / 1000.0
            for index in range(previous.count):
                if index >= n:
                    add(index, previous.count, held, fade)

    return Crowd(
        "scripted",
        _column(xs),
        _column(ys),
        _column(sxs),
        _column(sys_scale),
        _column(alpha),
        radius,
        damage,
        per_floor,
        shape,
        (),
    )


def n_max_of(lane: LaneTimeline) -> int:
    """Largest count the lane ever reaches, and at least 1."""
    if not lane.counts:
        return 1
    return max(1, max(int(count) for count in lane.counts))


def crossover_ms(lane: LaneTimeline) -> int | None:
    """Start of the first stretch with more than 32 balls.

    A lane whose count is already above 32 at millisecond 0 returns 0, even
    when the first floor stretch starts later (the ball pile's does). A lane
    that never crosses returns None.
    """
    if (
        lane.count_ms
        and lane.counts
        and int(lane.count_ms[0]) == 0
        and int(lane.counts[0]) > FEW_BALLS
    ):
        return 0
    for stretch in lane.stretches:
        if stretch.count > FEW_BALLS:
            return int(stretch.start_ms)
    return None


def life_schedule(
    lane: LaneTimeline, cap: int, n_max: int
) -> tuple[np.ndarray, np.ndarray]:
    """Birth and death time of every slot, each used at most once.

    born_ms is -1 when the slot is never used. die_ms is -1 when it never dies.
    """
    born_ms = np.full(cap, -1, dtype=np.int64)
    die_ms = np.full(cap, -1, dtype=np.int64)
    previous = 0
    for stamp, count in zip(lane.count_ms, lane.counts):
        drawn = min(cap, drawn_count(int(count), cap, n_max))
        when = int(stamp)
        if drawn > previous:
            slots = slice(previous, drawn)
            pending = born_ms[slots] == -1
            born_ms[slots] = np.where(pending, when, born_ms[slots])
        elif drawn < previous:
            slots = slice(drawn, previous)
            dying = (born_ms[slots] != -1) & (die_ms[slots] == -1)
            die_ms[slots] = np.where(dying, when, die_ms[slots])
        previous = drawn
    return born_ms, die_ms


# ---------------------------------------------------------------- pile kernel
#
# _simulate is today's collision step. pile_at and a full opening pile both call it.
# _simulate_life is that step plus births, deaths, a radius change, and the pour.


@dataclass(frozen=True)
class PelletField:
    """Shaded-pellet attributes. Positions come from the collision cache."""

    z: np.ndarray
    size: np.ndarray
    tone: np.ndarray
    shade: np.ndarray
    width: float
    radius: np.ndarray
    x: np.ndarray
    y: np.ndarray


@dataclass(frozen=True)
class _StoredSim:
    pos: np.ndarray
    alive: np.ndarray
    born: np.ndarray
    die: np.ndarray
    dt: float
    duration_s: float


def _sample_count(duration_s: float) -> int:
    return int(round(float(duration_s) * PILE_STORE_HZ)) + 1


@njit(cache=True)
def _cell(x, y, x0, y0, cs, nx, ny):
    cx = int((x - x0) / cs)
    cy = int((y - y0) / cs)
    if cx < 0:
        cx = 0
    elif cx >= nx:
        cx = nx - 1
    if cy < 0:
        cy = 0
    elif cy >= ny:
        cy = ny - 1
    return cx, cy


@njit(cache=True)
def _bin_plain(x, y, x0, y0, cs, nx, ny, head, nxt):
    for c in range(head.shape[0]):
        head[c] = -1
    for i in range(x.shape[0]):
        cx, cy = _cell(x[i], y[i], x0, y0, cs, nx, ny)
        c = cy * nx + cx
        nxt[i] = head[c]
        head[c] = i


@njit(cache=True)
def _bin(x, y, alive, x0, y0, cs, nx, ny, head, nxt):
    for c in range(head.shape[0]):
        head[c] = -1
    for i in range(x.shape[0]):
        if alive[i] == 0:
            continue
        cx, cy = _cell(x[i], y[i], x0, y0, cs, nx, ny)
        c = cy * nx + cx
        nxt[i] = head[c]
        head[c] = i


@njit(cache=True)
def _collide(x, y, vx, vy, r, e, x0, y0, cs, nx, ny, head, nxt):
    """One pass of pairwise impulses plus overlap push-out. Equal masses.

    Cells run from the floor up and the lower ball of a stacked pair gives way
    less, so the weight of a deep bed is carried in one pass instead of
    squeezing the bottom rows together.
    """
    for cy in range(ny - 1, -1, -1):
        for cx in range(nx):
            i = head[cy * nx + cx]
            while i != -1:
                for oy in range(-1, 2):
                    yy = cy + oy
                    if yy < 0 or yy >= ny:
                        continue
                    for ox in range(-1, 2):
                        xx = cx + ox
                        if xx < 0 or xx >= nx:
                            continue
                        j = head[yy * nx + xx]
                        while j != -1:
                            if j != i:
                                dx = x[j] - x[i]
                                dy = y[j] - y[i]
                                rs = r[i] + r[j]
                                d2 = dx * dx + dy * dy
                                if d2 < rs * rs and d2 > 1e-12:
                                    d = math.sqrt(d2)
                                    nxn = dx / d
                                    nyn = dy / d
                                    pen = PILE_PUSH * (rs - d)
                                    w_low = 0.5 - PILE_STACK_BIAS * abs(nyn)
                                    wi = w_low if dy < 0.0 else 1.0 - w_low
                                    x[i] -= wi * pen * nxn
                                    y[i] -= wi * pen * nyn
                                    x[j] += (1.0 - wi) * pen * nxn
                                    y[j] += (1.0 - wi) * pen * nyn
                                    vn = (vx[j] - vx[i]) * nxn + (vy[j] - vy[i]) * nyn
                                    if vn < 0.0:
                                        k = -0.5 * (1.0 + e) * vn
                                        vx[i] -= k * nxn
                                        vy[i] -= k * nyn
                                        vx[j] += k * nxn
                                        vy[j] += k * nyn
                            j = nxt[j]
                i = nxt[i]


@njit(cache=True)
def _bounds_plain(x, y, vx, vy, r, x0, x1, y_ceil, fy, mode):
    for i in range(x.shape[0]):
        ri = r[i]
        if x[i] < x0 + ri:
            x[i] = x0 + ri
            if vx[i] < 0.0:
                vx[i] = -PILE_E_WALL * vx[i]
        elif x[i] > x1 - ri:
            x[i] = x1 - ri
            if vx[i] > 0.0:
                vx[i] = -PILE_E_WALL * vx[i]
        if y[i] < y_ceil + ri:
            y[i] = y_ceil + ri
            if vy[i] < 0.0:
                vy[i] = -PILE_E_WALL * vy[i]
        if y[i] > fy - ri:
            y[i] = fy - ri
            if vy[i] > 0.0:
                if mode == _FLOOR_KICK and np.random.random() < PILE_KICK_SHARE:
                    kick = PILE_KICK_MIN + (PILE_KICK_MAX - PILE_KICK_MIN) * np.random.random()
                    up = PILE_E_FLOOR * vy[i]
                    vy[i] = -(up if up > kick else kick)
                elif mode != _FLOOR_SETTLE:
                    vy[i] = -PILE_E_FLOOR * vy[i]
                else:
                    vy[i] = -PILE_E_SETTLE * vy[i] if vy[i] > 60.0 else 0.0
                    vx[i] *= 0.8


@njit(cache=True)
def _bounds(x, y, vx, vy, r, alive, x0, x1, y_ceil, fy, mode):
    for i in range(x.shape[0]):
        if alive[i] == 0:
            continue
        ri = r[i]
        if x[i] < x0 + ri:
            x[i] = x0 + ri
            if vx[i] < 0.0:
                vx[i] = -PILE_E_WALL * vx[i]
        elif x[i] > x1 - ri:
            x[i] = x1 - ri
            if vx[i] > 0.0:
                vx[i] = -PILE_E_WALL * vx[i]
        if y[i] < y_ceil + ri:
            y[i] = y_ceil + ri
            if vy[i] < 0.0:
                vy[i] = -PILE_E_WALL * vy[i]
        if y[i] > fy - ri:
            y[i] = fy - ri
            if vy[i] > 0.0:
                if mode == _FLOOR_KICK and np.random.random() < PILE_KICK_SHARE:
                    kick = PILE_KICK_MIN + (PILE_KICK_MAX - PILE_KICK_MIN) * np.random.random()
                    up = PILE_E_FLOOR * vy[i]
                    vy[i] = -(up if up > kick else kick)
                elif mode != _FLOOR_SETTLE:
                    vy[i] = -PILE_E_FLOOR * vy[i]
                else:
                    vy[i] = -PILE_E_SETTLE * vy[i] if vy[i] > 60.0 else 0.0
                    vx[i] *= 0.8


@njit(cache=True)
def _simulate(x, y, vx, vy, r, breaks_ms, floor_ys, x0, x1, y_ceil, y_bottom, seed, out):
    np.random.seed(seed)
    n = x.shape[0]
    cs = 2.0 * r.max()
    nx = int((x1 - x0) / cs) + 1
    ny = int((y_bottom - y_ceil) / cs) + 1
    head = np.empty(nx * ny, np.int64)
    nxt = np.empty(n, np.int64)
    dt = 1.0 / PILE_HZ
    damp = 1.0 - PILE_AIR * dt
    every = PILE_HZ // PILE_STORE_HZ
    steps = (out.shape[0] - 1) * every
    nb = breaks_ms.shape[0]
    n_floors = floor_ys.shape[0]
    broken = 0
    for step in range(steps + 1):
        if step % every == 0:
            fr = step // every
            for i in range(n):
                out[fr, i, 0] = x[i]
                out[fr, i, 1] = y[i]
        if step == steps:
            break
        t_ms = step * 1000.0 / PILE_HZ
        while broken < nb and breaks_ms[broken] <= t_ms:
            broken += 1
        live = broken < n_floors
        fy = floor_ys[broken] if live else y_bottom
        e = PILE_E_BALL if live else PILE_E_SETTLE
        for i in range(n):
            vy[i] += PILE_G * dt
            vx[i] *= damp
            vy[i] *= damp
            x[i] += vx[i] * dt
            y[i] += vy[i] * dt
        _bin_plain(x, y, x0, y_ceil, cs, nx, ny, head, nxt)
        for p in range(PILE_PASSES):
            _collide(x, y, vx, vy, r, e, x0, y_ceil, cs, nx, ny, head, nxt)
            if not live:
                mode = _FLOOR_SETTLE
            elif p == PILE_PASSES - 1:
                mode = _FLOOR_KICK
            else:
                mode = _FLOOR_BOUNCE
            _bounds_plain(x, y, vx, vy, r, x0, x1, y_ceil, fy, mode)


@njit(cache=True)
def _store_life(x, y, alive, out_pos, out_alive, fr):
    for i in range(x.shape[0]):
        out_pos[fr, i, 0] = x[i]
        out_pos[fr, i, 1] = y[i]
        out_alive[fr, i] = alive[i]


@njit(cache=True)
def _simulate_life(
    x, y, vx, vy, r, alive,
    born_ms, die_ms, spawn_vx, spawn_vy, pack_r,
    count_ms, count_drawn, count_rad,
    breaks_ms, floor_ys,
    x0, x1, y_ceil, y_bottom,
    finish_ms, pour_y, max_r, seed, start_step, lock_r,
    out_pos, out_alive,
):
    np.random.seed(seed)
    n = x.shape[0]
    cs = 2.0 * max_r
    if cs < 1e-3:
        cs = 1.0
    nx = int((x1 - x0) / cs) + 1
    ny = int((y_bottom - y_ceil) / cs) + 1
    if nx < 1:
        nx = 1
    if ny < 1:
        ny = 1
    head = np.empty(nx * ny, np.int64)
    nxt = np.empty(n, np.int64)
    dt = 1.0 / PILE_HZ
    damp = 1.0 - PILE_AIR * dt
    every = PILE_HZ // PILE_STORE_HZ
    steps = (out_pos.shape[0] - 1) * every
    nb = breaks_ms.shape[0]
    n_floors = floor_ys.shape[0]
    n_counts = count_ms.shape[0]
    broken = 0
    ev = 0
    drawn = 0
    base_r = 2.0
    if start_step < 0:
        start_step = 0
    if start_step > steps:
        start_step = steps
    for step in range(start_step):
        if step % every == 0:
            _store_life(x, y, alive, out_pos, out_alive, step // every)
    for step in range(start_step, steps + 1):
        if step % every == 0:
            _store_life(x, y, alive, out_pos, out_alive, step // every)
        if step == steps:
            break
        t_ms = step * 1000.0 / PILE_HZ
        while broken < nb and breaks_ms[broken] <= t_ms:
            broken += 1
        while ev < n_counts and count_ms[ev] <= t_ms:
            drawn = count_drawn[ev]
            base_r = count_rad[ev]
            ev += 1
        for i in range(n):
            if alive[i] != 0 or born_ms[i] < 0 or t_ms < born_ms[i]:
                continue
            parent = i - 1 if i > 0 else 0
            if alive[parent] == 0:
                parent = -1
                for j in range(n):
                    if alive[j] != 0:
                        parent = j
                        break
            if parent < 0:
                continue
            x[i] = x[parent]
            y[i] = y[parent]
            vx[i] = spawn_vx[i]
            vy[i] = spawn_vy[i]
            alive[i] = 1
        for i in range(n):
            if alive[i] == 0:
                continue
            if die_ms[i] >= 0 and t_ms >= die_ms[i] + 300.0:
                alive[i] = 0
                y[i] = -10000.0
                vx[i] = 0.0
                vy[i] = 0.0
        if lock_r == 0:
            use_pack = drawn >= SHAFT_FULL
            for i in range(n):
                if alive[i] == 0:
                    continue
                ri = pack_r[i] if use_pack else base_r
                if die_ms[i] >= 0 and t_ms >= die_ms[i]:
                    fade = 1.0 - (t_ms - die_ms[i]) / 300.0
                    if fade < 0.0:
                        fade = 0.0
                    ri *= fade
                r[i] = ri
        pour = t_ms >= finish_ms
        live = (not pour) and (broken < n_floors)
        if pour:
            fy = y_bottom + 5000.0
            e = PILE_E_SETTLE
        elif live:
            fy = floor_ys[broken]
            e = PILE_E_BALL
        else:
            fy = y_bottom
            e = PILE_E_SETTLE
        for i in range(n):
            if alive[i] == 0:
                continue
            vy[i] += PILE_G * dt
            vx[i] *= damp
            vy[i] *= damp
            x[i] += vx[i] * dt
            y[i] += vy[i] * dt
        _bin(x, y, alive, x0, y_ceil, cs, nx, ny, head, nxt)
        for p in range(PILE_PASSES):
            _collide(x, y, vx, vy, r, e, x0, y_ceil, cs, nx, ny, head, nxt)
            if not live:
                mode = _FLOOR_SETTLE
            elif p == PILE_PASSES - 1:
                mode = _FLOOR_KICK
            else:
                mode = _FLOOR_BOUNCE
            _bounds(x, y, vx, vy, r, alive, x0, x1, y_ceil, fy, mode)
        if pour:
            for i in range(n):
                if alive[i] != 0 and y[i] > pour_y:
                    alive[i] = 0
                    y[i] = -10000.0
                    vx[i] = 0.0
                    vy[i] = 0.0


@lru_cache(maxsize=None)
def _make_field(seed: int, n_floors: int, box: tuple[int, int, int, int]) -> PelletField:
    """Hex-packed block from floor 1 up to the shaft top, as in the reel's first frame."""
    ix0, iy0, ix1, _iy1 = inner_box(box)
    floor = float(floor_y(1, n_floors))
    d = 2.0 * PILE_R_LARGE + PILE_GAP
    row_h = d * math.sqrt(3.0) / 2.0
    xs: list[float] = []
    ys: list[float] = []
    y = floor - PILE_R_LARGE
    row = 0
    while y - PILE_R_LARGE >= iy0 + PILE_TOP_GAP:
        x = ix0 + PILE_R_LARGE + (d * 0.5 if row % 2 else 0.0)
        while x <= ix1 - PILE_R_LARGE + 1e-6:
            xs.append(x)
            ys.append(y)
            x += d
        y -= row_h
        row += 1
    n = len(xs)
    rng = np.random.default_rng(seed)
    small = rng.random(n) < PILE_SMALL_SHARE
    xa = np.asarray(xs, np.float64) + rng.uniform(-0.2, 0.2, n)
    xa = np.clip(xa, ix0 + PILE_R_LARGE, ix1 - PILE_R_LARGE)
    return PelletField(
        z=rng.uniform(0.0, 10.0, n),
        size=small.astype(np.int64),
        tone=rng.integers(0, 64, n),
        shade=rng.uniform(0.86, 1.12, n),
        width=float(ix1 - ix0 - 12),
        radius=np.where(small, PILE_R_SMALL, PILE_R_LARGE).astype(np.float64),
        x=xa,
        y=np.asarray(ys, np.float64),
    )


def field(n_floors: int, box: tuple[int, int, int, int]) -> PelletField:
    """Pellet attributes for one shaft. Collision positions are filled by the sim."""
    return _make_field(PILE_SEED, n_floors, tuple(box))


def _floors(n_floors: int) -> np.ndarray:
    return np.asarray([float(floor_y(i, n_floors)) for i in range(1, n_floors + 1)], np.float64)


def _plain_positions(
    breaks_ms: tuple[int, ...],
    n_floors: int,
    box: tuple[int, int, int, int],
    duration_s: float,
    seed: int,
) -> np.ndarray:
    """Today's pile, same seed, same step, same store rate."""
    spawned = _make_field(int(seed), n_floors, tuple(box))
    x = spawned.x.copy()
    y = spawned.y.copy()
    r = spawned.radius.copy()
    vx = np.zeros(x.size, np.float64)
    vy = np.zeros(x.size, np.float64)
    out = np.empty((_sample_count(duration_s), x.size, 2), np.float32)
    ix0, iy0, ix1, _iy1 = inner_box(box)
    _simulate(
        x,
        y,
        vx,
        vy,
        r,
        np.asarray(breaks_ms, np.int64),
        _floors(n_floors),
        float(ix0),
        float(ix1),
        float(iy0),
        float(INNER_BOTTOM),
        int(seed) % (2**31),
        out,
    )
    return out


@dataclass(frozen=True)
class PileSim:
    """Positions at every stored frame from t=0 through duration_s. Shape (samples, n, 2)."""

    pos: np.ndarray
    dt: float
    duration_s: float

    def at(self, t: float) -> tuple[np.ndarray, np.ndarray]:
        t = min(max(float(t), 0.0), self.duration_s)
        f = t / self.dt
        last = self.pos.shape[0] - 1
        near = int(round(f))
        if abs(f - near) < 1e-6:
            sample = self.pos[min(near, last)]
        else:
            i = int(f)
            if i >= last:
                sample = self.pos[last]
            else:
                u = np.float32(f - i)
                sample = self.pos[i] * (np.float32(1.0) - u) + self.pos[i + 1] * u
        return sample[:, 0].astype(np.float64), sample[:, 1].astype(np.float64)


@lru_cache(maxsize=None)
def _pile_sim(
    breaks_ms: tuple[int, ...],
    n_floors: int,
    box: tuple[int, int, int, int],
    duration_s: float,
) -> PileSim:
    pos = _plain_positions(tuple(breaks_ms), int(n_floors), tuple(box), float(duration_s), PILE_SEED)
    return PileSim(pos=pos, dt=1.0 / PILE_STORE_HZ, duration_s=float(duration_s))


def pile_at(
    breaks_ms: tuple[int, ...],
    n_floors: int,
    box: tuple[int, int, int, int],
    duration_s: float,
    t: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Absolute pellet centers at time t. The sim is cached on the lane and the shaft."""
    return _pile_sim(tuple(breaks_ms), int(n_floors), tuple(int(v) for v in box), float(duration_s)).at(t)


def _is_plain_pile(lane: LaneTimeline, born: np.ndarray, die: np.ndarray, cap: int, n_max: int, duration_s: float) -> bool:
    """Full hex pack on today's step for a run that ends before the pour.

    After the finish the life kernel takes over so the floor can drop away.
    Before that the two kernels match, which is what the opening frame locks.
    """
    if crossover_ms(lane) != 0 or not lane.counts or int(lane.counts[0]) <= FEW_BALLS:
        return False
    drawn0 = drawn_count(int(lane.counts[0]), cap, n_max)
    if drawn0 != cap or drawn0 < SHAFT_FULL:
        return False
    if born.shape[0] != cap or not np.all(born == 0) or np.any(die >= 0):
        return False
    return float(lane.finish_ms) >= float(duration_s) * 1000.0


def _count_events(lane: LaneTimeline, cap: int, n_max: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    stamps: list[int] = []
    drawn: list[int] = []
    radii: list[float] = []
    for stamp, count in zip(lane.count_ms, lane.counts):
        value = min(cap, drawn_count(int(count), cap, n_max))
        stamps.append(int(stamp))
        drawn.append(value)
        radii.append(float(ball_radius(max(value, 1), 1, False)))
    if not stamps:
        return (
            np.zeros(0, np.int64),
            np.zeros(0, np.int64),
            np.zeros(0, np.float64),
        )
    return (
        np.asarray(stamps, np.int64),
        np.asarray(drawn, np.int64),
        np.asarray(radii, np.float64),
    )


def _radii_locked(drawn: np.ndarray, die: np.ndarray) -> bool:
    if drawn.size == 0 or np.any(die >= 0):
        return False
    if np.all(drawn >= SHAFT_FULL):
        return True
    return bool(np.all(drawn < SHAFT_FULL) and np.all(drawn == drawn[0]))


def _max_collision_radius(pack_r: np.ndarray, drawn: np.ndarray) -> float:
    max_r = float(np.max(pack_r)) if pack_r.size else PILE_R_LARGE
    for value in drawn:
        if int(value) < SHAFT_FULL:
            max_r = max(max_r, ball_radius(max(int(value), 1), 1, False))
    return max(max_r, 1e-3)


def _count_cross_ms(lane: LaneTimeline) -> int | None:
    """First millisecond the live count is above 32.

    That stamp can be earlier than the stretch that carries the new count:
    the count changes on the break, and the next stretch starts after the fall.
    The picture samples the count, so the sim has to be running at the stamp.
    """
    if crossover_ms(lane) is None:
        return None
    for stamp, count in zip(lane.count_ms, lane.counts):
        if int(count) > FEW_BALLS:
            return int(stamp)
    return crossover_ms(lane)


def _start_step(crossover: int, steps: int) -> int:
    if crossover <= 0:
        return 0
    step = int(math.ceil(crossover * PILE_HZ / 1000.0 - 1e-12))
    return min(max(step, 0), steps)


def _spawn_velocities(cap: int, seed: int) -> tuple[np.ndarray, np.ndarray]:
    vx = np.zeros(cap, np.float64)
    vy = np.zeros(cap, np.float64)
    for i in range(cap):
        rng = np.random.default_rng(int(seed) + i)
        speed = float(rng.uniform(180.0, 760.0))
        angle = float(rng.uniform(-math.pi, math.pi))
        vx[i] = speed * math.cos(angle)
        vy[i] = speed * math.sin(angle)
    return vx, vy


def _place_state(
    lane: LaneTimeline,
    box: tuple[int, int, int, int],
    shape: str,
    seed: int,
    cap: int,
    born: np.ndarray,
    steps: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]:
    """Positions, alive flags, pack radii, and the first integrated step."""
    n_floors = len(lane.floor_hp)
    packed = _make_field(int(seed), n_floors, tuple(box))
    pack_r = np.full(cap, PILE_R_LARGE, np.float64)
    n_pack = min(cap, int(packed.radius.size))
    pack_r[:n_pack] = packed.radius[:n_pack]
    x = np.zeros(cap, np.float64)
    y = np.full(cap, -10000.0, np.float64)
    alive = np.zeros(cap, np.uint8)
    start_ms = _count_cross_ms(lane)
    if start_ms == 0:
        slots = np.flatnonzero(born == 0)
        for k, slot in enumerate(slots):
            if k >= packed.x.size:
                break
            i = int(slot)
            x[i] = packed.x[k]
            y[i] = packed.y[k]
            alive[i] = 1
        return x, y, alive, pack_r, 0
    # scripted_balls is empty once the count is above 32, so place the parents
    # one millisecond earlier, while they are still the scripted crowd.
    prev_ms = max(0, int(start_ms or 0) - 1)
    n_prev = int(lane.count_at(prev_ms))
    scripted = scripted_balls(lane, tuple(box), prev_ms / 1000.0, shape)
    n = min(n_prev, int(scripted.xs.size), cap)
    for i in range(n):
        x[i] = float(scripted.xs[i])
        y[i] = float(scripted.ys[i])
        alive[i] = 1
    return x, y, alive, pack_r, _start_step(int(start_ms or 0), steps)


def _initial_radii(pack_r: np.ndarray, drawn0: int) -> np.ndarray:
    if int(drawn0) >= SHAFT_FULL:
        return pack_r.copy()
    radii = np.empty(pack_r.shape[0], np.float64)
    radii[:] = ball_radius(max(int(drawn0), 1), 1, False)
    return radii


def _life_positions(
    lane: LaneTimeline,
    box: tuple[int, int, int, int],
    shape: str,
    seed: int,
    duration_s: float,
    cap: int,
    n_max: int,
    born: np.ndarray,
    die: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    samples = _sample_count(duration_s)
    steps = (samples - 1) * (PILE_HZ // PILE_STORE_HZ)
    x, y, alive, pack_r, start = _place_state(lane, box, shape, seed, cap, born, steps)
    count_ms, count_drawn, count_rad = _count_events(lane, cap, n_max)
    drawn0 = int(count_drawn[0]) if count_drawn.size else 0
    r = _initial_radii(pack_r, drawn0)
    spawn_vx, spawn_vy = _spawn_velocities(cap, seed)
    out = np.empty((samples, cap, 2), np.float32)
    out_alive = np.zeros((samples, cap), np.uint8)
    ix0, iy0, ix1, _iy1 = inner_box(box)
    _simulate_life(
        x,
        y,
        np.zeros(cap, np.float64),
        np.zeros(cap, np.float64),
        r,
        alive,
        born.astype(np.int64),
        die.astype(np.int64),
        spawn_vx,
        spawn_vy,
        pack_r,
        count_ms,
        count_drawn,
        count_rad,
        np.asarray(lane.breaks_ms, np.int64),
        _floors(len(lane.floor_hp)),
        float(ix0),
        float(ix1),
        float(iy0),
        float(INNER_BOTTOM),
        float(lane.finish_ms),
        float(INNER_BOTTOM + POUR_PAST),
        float(_max_collision_radius(pack_r, count_drawn)),
        int(seed) % (2**31),
        int(start),
        1 if _radii_locked(count_drawn, die) else 0,
        out,
        out_alive,
    )
    return out, out_alive


def _canonical(lane: LaneTimeline, box: tuple[int, int, int, int], seed: int, duration_s: float, cap: int) -> dict:
    n_floors = len(lane.floor_hp)
    return {
        "box": [int(v) for v in box],
        "breaks": [int(v) for v in lane.breaks_ms],
        "cap": int(cap),
        "counts": [[int(stamp), int(count)] for stamp, count in zip(lane.count_ms, lane.counts)],
        "duration_s": float(duration_s),
        "finish_ms": int(lane.finish_ms),
        "floors": [int(floor_y(i, n_floors)) for i in range(1, n_floors + 1)],
        "seed": int(seed),
        "stretches": [
            [int(stretch.start_ms), int(stretch.end_ms), int(stretch.count), int(stretch.floor)]
            for stretch in lane.stretches
        ],
        "version": int(CROWD_SIM_VERSION),
    }


def cache_path(
    lane: LaneTimeline,
    box: tuple[int, int, int, int],
    seed: int,
    duration_s: float,
    cache_dir: Path,
) -> Path:
    """`<cache_dir>/<sha256[:32]>.npz`. The hash includes duration_s."""
    cap = shaft_cap(tuple(int(v) for v in box), len(lane.floor_hp))
    payload = json.dumps(
        _canonical(lane, tuple(int(v) for v in box), int(seed), float(duration_s), cap),
        sort_keys=True,
        separators=(",", ":"),
    )
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]
    return Path(cache_dir) / f"{digest}.npz"


def _remember(key: str, stored: _StoredSim) -> _StoredSim:
    _MEMORY[key] = stored
    while len(_MEMORY) > 4:
        _MEMORY.pop(next(iter(_MEMORY)))
    return stored


def _load_npz(path: Path, samples: int, cap: int) -> _StoredSim | None:
    try:
        with np.load(path) as data:
            pos = np.array(data["pos"])
            alive = np.array(data["alive"])
            born = np.array(data["born"])
            die = np.array(data["die"])
    except (OSError, ValueError, KeyError, EOFError):
        path.unlink(missing_ok=True)
        return None
    if pos.shape != (samples, cap, 2) or alive.shape != (samples, cap):
        path.unlink(missing_ok=True)
        return None
    if pos.dtype != np.float32 or born.shape != (cap,) or die.shape != (cap,):
        path.unlink(missing_ok=True)
        return None
    return _StoredSim(pos, alive, born, die, 1.0 / PILE_STORE_HZ, 0.0)


def _write_npz(path: Path, stored: _StoredSim) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f"{path.stem}.tmp.npz"
    np.savez(
        tmp,
        pos=np.asarray(stored.pos, np.float32),
        alive=np.asarray(stored.alive, np.uint8),
        born=np.asarray(stored.born, np.int32),
        die=np.asarray(stored.die, np.int32),
    )
    os.replace(tmp, path)


def _load_or_simulate(
    lane: LaneTimeline,
    box: tuple[int, int, int, int],
    seed: int,
    duration_s: float,
    cache_dir: Path,
    shape: str,
    cap: int,
    n_max: int,
) -> _StoredSim:
    path = cache_path(lane, box, seed, duration_s, cache_dir)
    key = str(path)
    cached = _MEMORY.get(key)
    samples = _sample_count(duration_s)
    if cached is not None and cached.pos.shape == (samples, cap, 2):
        return cached
    loaded = _load_npz(path, samples, cap)
    if loaded is not None:
        loaded = _StoredSim(loaded.pos, loaded.alive, loaded.born, loaded.die, loaded.dt, float(duration_s))
        return _remember(key, loaded)
    born, die = life_schedule(lane, cap, n_max)
    if _is_plain_pile(lane, born, die, cap, n_max, duration_s):
        if int(seed) == PILE_SEED:
            pos = _pile_sim(tuple(lane.breaks_ms), len(lane.floor_hp), box, float(duration_s)).pos
        else:
            pos = _plain_positions(tuple(lane.breaks_ms), len(lane.floor_hp), box, duration_s, seed)
        if pos.shape[1] != cap:
            pos, alive = _life_positions(lane, box, shape, seed, duration_s, cap, n_max, born, die)
        else:
            alive = np.ones(pos.shape[:2], np.uint8)
    else:
        pos, alive = _life_positions(lane, box, shape, seed, duration_s, cap, n_max, born, die)
    stored = _StoredSim(
        pos,
        np.asarray(alive, np.uint8),
        born.astype(np.int32),
        die.astype(np.int32),
        1.0 / PILE_STORE_HZ,
        float(duration_s),
    )
    _write_npz(path, stored)
    return _remember(key, stored)


def _sample_positions(
    pos: np.ndarray, alive: np.ndarray, t: float, duration_s: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """30 Hz linear blend. Matches PileSim.at when every slot stays alive."""
    dt = 1.0 / PILE_STORE_HZ
    t = min(max(float(t), 0.0), float(duration_s))
    f = t / dt
    last = pos.shape[0] - 1
    near = int(round(f))
    exact = abs(f - near) < 1e-6
    if exact or int(f) >= last:
        k = min(near, last) if exact else last
        sample = pos[k]
        return sample[:, 0].astype(np.float64), sample[:, 1].astype(np.float64), alive[k].astype(bool)
    i = int(f)
    u = np.float32(f - i)
    blended = pos[i] * (np.float32(1.0) - u) + pos[i + 1] * u
    a0 = alive[i].astype(bool)
    a1 = alive[i + 1].astype(bool)
    if bool(a0.all()) and bool(a1.all()):
        return blended[:, 0].astype(np.float64), blended[:, 1].astype(np.float64), a0
    both = a0 & a1
    xs = np.where(both, blended[:, 0], np.where(a0, pos[i, :, 0], pos[i + 1, :, 0])).astype(np.float64)
    ys = np.where(both, blended[:, 1], np.where(a0, pos[i, :, 1], pos[i + 1, :, 1])).astype(np.float64)
    mask = (a0 | a1) & (ys > -5000.0)
    return xs, ys, mask


def _sim_crowd(
    lane: LaneTimeline,
    box: tuple[int, int, int, int],
    t: float,
    shape: str,
    cap: int,
    n_max: int,
    duration_s: float,
    stored: _StoredSim,
) -> Crowd:
    ms = int(round(t * 1000.0))
    count = lane.count_at(ms)
    damage = int(lane.damage_per_hit_at(ms))
    per_floor = lane.damage_rule.per == "floor" and lane.damage_rule.op != "const"
    radius = ball_radius(drawn_count(count, cap, n_max), damage, per_floor)
    xs, ys, mask = _sample_positions(stored.pos, stored.alive, t, duration_s)
    born = stored.born.astype(np.int64)
    die = stored.die.astype(np.int64)
    alpha = np.ones(cap, np.float64)
    age = t - die.astype(np.float64) / 1000.0
    fading = (die >= 0) & (age >= 0.0)
    alpha[fading] = np.clip(1.0 - age[fading] / FADE_S, 0.0, 1.0)
    visible = mask & (alpha > 0.0)
    born_age = t - born.astype(np.float64) / 1000.0
    fresh = (born > 0) & (born_age >= 0.0) & (born_age < BIRTH_WINDOW_S) & visible
    births = tuple(
        (float(xs[i]), float(ys[i]), float(born_age[i])) for i in np.flatnonzero(fresh)
    )
    if radius <= PELLET_RADIUS + 1e-6:
        ys_out = ys.copy()
        ys_out[~visible] = -10000.0
        alpha_out = np.where(visible, alpha, 0.0).astype(np.float64)
        ones = np.ones(cap, np.float64)
        return Crowd("sim", xs, ys_out, ones, ones, alpha_out, radius, damage, per_floor, shape, births, False)
    chosen = np.flatnonzero(visible)
    ones = np.ones(chosen.size, np.float64)
    return Crowd(
        "sim",
        xs[chosen],
        ys[chosen],
        ones,
        ones,
        alpha[chosen],
        radius,
        damage,
        per_floor,
        shape,
        births,
        True,
    )


def crowd_at(
    lane: LaneTimeline,
    box: tuple[int, int, int, int],
    t: float,
    shape: str = "circle",
    seed: int = PILE_SEED,
    duration_s: float | None = None,
    cache_dir: Path | None = None,
) -> Crowd:
    """Balls on screen at t seconds. Scripted under 33, otherwise the capacity sim."""
    ms = int(round(float(t) * 1000.0))
    if crossover_ms(lane) is None or lane.count_at(ms) <= FEW_BALLS:
        return scripted_balls(lane, tuple(int(v) for v in box), float(t), shape)
    if duration_s is None:
        duration_s = lane.finish_ms / 1000.0 + 1.5
    if cache_dir is None:
        cache_dir = _DEFAULT_CACHE
    box_t = tuple(int(v) for v in box)
    cap = shaft_cap(box_t, len(lane.floor_hp))
    n_max = n_max_of(lane)
    stored = _load_or_simulate(lane, box_t, int(seed), float(duration_s), Path(cache_dir), shape, cap, n_max)
    return _sim_crowd(lane, box_t, float(t), shape, cap, n_max, float(duration_s), stored)
