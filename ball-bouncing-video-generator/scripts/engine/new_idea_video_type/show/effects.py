"""Shards, bursts, spark streams, and the camera shake. Moved out of render."""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from new_idea_video_type.race.timeline import Timeline


@dataclass(frozen=True)
class Burst:
    vx: np.ndarray
    vy: np.ndarray
    life: np.ndarray
    size: np.ndarray
    offset: np.ndarray


@dataclass(frozen=True)
class SparkStream:
    birth: np.ndarray
    x0: np.ndarray
    vx: np.ndarray
    vy: np.ndarray
    life: np.ndarray
    gate: np.ndarray
    size: np.ndarray


@dataclass(frozen=True)
class Shards:
    x: np.ndarray
    vx: np.ndarray
    vy: np.ndarray
    spin: np.ndarray
    angle: np.ndarray
    length: np.ndarray


@lru_cache(maxsize=None)
def burst(seed: int, n: int, speed: tuple[float, float], angle: tuple[float, float],
          life: tuple[float, float], spread: float = 0.0) -> Burst:
    """Particle velocities. Angles are degrees, 0 = right, -90 = straight up."""
    rng = np.random.default_rng(seed)
    a = np.radians(rng.uniform(angle[0], angle[1], n))
    v = rng.uniform(speed[0], speed[1], n)
    return Burst(
        vx=np.cos(a) * v,
        vy=np.sin(a) * v,
        life=rng.uniform(life[0], life[1], n),
        size=rng.integers(0, 3, n),
        offset=rng.uniform(-spread, spread, n),
    )


@lru_cache(maxsize=None)
def spark_stream(seed: int, rate: float, speed: tuple[float, float],
                 angle: tuple[float, float], life: tuple[float, float],
                 duration_s: float) -> SparkStream:
    rng = np.random.default_rng(seed)
    n = int(rate * (duration_s + 1))
    birth = np.sort(rng.uniform(-0.5, duration_s + 0.5, n))
    a = np.radians(rng.uniform(angle[0], angle[1], n))
    v = rng.uniform(speed[0], speed[1], n)
    return SparkStream(
        birth=birth,
        x0=rng.random(n),
        vx=np.cos(a) * v,
        vy=np.sin(a) * v,
        life=rng.uniform(life[0], life[1], n),
        gate=rng.random(n),
        size=rng.integers(0, 3, n),
    )


@lru_cache(maxsize=None)
def shards(seed: int, x0: float, x1: float, n: int = 15) -> Shards:
    """Pieces of a floor line flying apart after a break."""
    rng = np.random.default_rng(seed)
    edges = np.linspace(x0, x1, n + 1)
    centers = (edges[:-1] + edges[1:]) / 2 + rng.uniform(-3, 3, n)
    rel = (centers - (x0 + x1) / 2) / max((x1 - x0) / 2, 1.0)
    return Shards(
        x=centers,
        vx=rel * 210 + rng.uniform(-60, 60, n),
        vy=rng.uniform(-300, -40, n),
        spin=rng.uniform(-13, 13, n),
        angle=rng.uniform(-0.15, 0.15, n),
        length=np.full(n, (x1 - x0) / n * 0.9),
    )


def camera_shake(t: float, timeline: Timeline) -> tuple[float, float]:
    """Today's camera shake. Lane 1 breaks hit harder than lane 2; the win hits hardest."""
    dx = dy = 0.0
    events: list[tuple[float, float, int]] = []
    for number, lane in enumerate(timeline.lanes, start=1):
        base, step, seed0 = (3.0, 0.6, 100) if number == 1 else (2.2, 0.25, 200)
        for i, stamp in enumerate(lane.breaks_ms):
            events.append((stamp / 1000.0, base + step * i, seed0 + i))
    events.append((timeline.finish_ms(timeline.order()[0]) / 1000.0, 9.0, 300))
    for tb, amp, seed in events:
        age = t - tb
        if 0 <= age < 0.45:
            env = amp * math.exp(-age / 0.10)
            ph = seed * 1.618
            dx += env * math.sin(2 * math.pi * 24 * age + ph)
            dy += env * math.cos(2 * math.pi * 19 * age + ph * 0.7)
    return dx, dy
