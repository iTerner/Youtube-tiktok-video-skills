"""Drone bed and race mix. No voice, no sample files."""

import math
import wave
from pathlib import Path

import numpy as np

from new_idea_video_type.race.timeline import LaneTimeline, Timeline
from new_idea_video_type.show.timemap import TimeMap

SAMPLE_RATE = 44100
HIT_HZ = 440.0

_DRONE_HZ = 55.0
_DRONE_AMP = 0.04
_MIX_GAIN = 0.9
_CROWD = 32
_TAP_AMP = 0.16
_TAP_SPREAD = 3.0  # semitones either side, so a crowd is many balls, not one


def crowd_taps_per_s(hit_rate: float) -> float:
    """Audible bounces per second for a crowd. More balls tap faster, never a hiss."""
    if hit_rate <= 0.0:
        return 0.0
    return min(float(hit_rate), 4.0 + 2.0 * math.log10(max(float(hit_rate), 1.0)))


def hit_hz(damage: int, speed: float) -> float:
    """Hit frequency. One damage at 1x is 440 Hz; 1000 damage is one octave higher."""
    return HIT_HZ * 2.0 ** (math.log10(max(int(damage), 1)) / 3.0) * speed


def synth_bed(seconds: float) -> np.ndarray:
    """Drone only. Float32 mono, length ``round(seconds * SAMPLE_RATE)``, peak at most 1."""
    n = round(seconds * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    buf = _DRONE_AMP * np.sin(2.0 * math.pi * _DRONE_HZ * t)
    np.multiply(buf, _MIX_GAIN, out=buf)
    np.clip(buf, -1.0, 1.0, out=buf)
    return buf.astype(np.float32)


def write_wav(path: Path, samples: np.ndarray) -> None:
    """Write ``samples`` as mono 16-bit PCM at ``SAMPLE_RATE``."""
    clipped = np.clip(np.asarray(samples, dtype=np.float64), -1.0, 1.0)
    pcm = np.rint(clipped * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(pcm.tobytes())


def synth(timeline: Timeline, clock: TimeMap) -> np.ndarray:
    """Float32 mono mix on the video clock, peak at most 1. The drone stays at 55 Hz.

    Starts from the unclipped drone and applies the 0.9 gain once. Does not call
    ``synth_bed``, or that gain would be applied twice.
    """
    n = round(clock.n_frames() / clock.fps * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    buf = _DRONE_AMP * np.sin(2.0 * math.pi * _DRONE_HZ * t)
    for lane in timeline.lanes:
        _place_hits(buf, lane, clock)
        _place_thuds(buf, lane, clock)
    _place_stings(buf, timeline, clock)
    for number, lane in enumerate(timeline.lanes, start=1):
        _place_crowd_taps(buf, lane, clock, number)
    np.multiply(buf, _MIX_GAIN, out=buf)
    np.clip(buf, -1.0, 1.0, out=buf)
    return buf.astype(np.float32)


def _tone(freq: float, seconds: float, amp: float, tau: float) -> np.ndarray:
    count = round(seconds * SAMPLE_RATE)
    if count <= 0:
        return np.empty(0, dtype=np.float64)
    t = np.arange(count, dtype=np.float64) / SAMPLE_RATE
    return amp * np.exp(-t / tau) * np.sin(2.0 * math.pi * freq * t)


def _place(buf: np.ndarray, start: int, layer: np.ndarray) -> None:
    """Add ``layer`` at ``start``. Ignore an empty layer or a start past the end; cut the tail."""
    if layer.size == 0 or start >= buf.shape[0]:
        return
    if start < 0:
        layer = layer[-start:]
        if layer.size == 0:
            return
        start = 0
    end = min(buf.shape[0], start + layer.shape[0])
    buf[start:end] += layer[: end - start]


def _place_at(buf: np.ndarray, video_s: float, layer: np.ndarray) -> None:
    _place(buf, round(video_s * SAMPLE_RATE), layer)


def _place_hits(buf: np.ndarray, lane: LaneTimeline, clock: TimeMap) -> None:
    for hit in lane.hits_between(0, lane.finish_ms + 1):
        video_s = clock.video_s(hit)
        speed = clock.speed(video_s)
        freq = hit_hz(lane.damage_per_hit_at(hit), speed)
        _place_at(buf, video_s, _tone(freq, 0.080, 0.35, 0.030))


def _place_thuds(buf: np.ndarray, lane: LaneTimeline, clock: TimeMap) -> None:
    for break_ms in lane.breaks_ms:
        video_s = clock.video_s(break_ms)
        speed = clock.speed(video_s)
        _place_at(buf, video_s, _tone(90.0 * speed, 0.120, 0.22, 0.040))


def _place_stings(buf: np.ndarray, timeline: Timeline, clock: TimeMap) -> None:
    if not timeline.lanes:
        return
    winner = timeline.order()[0]
    for number, lane in enumerate(timeline.lanes, start=1):
        video_s = clock.video_s(lane.finish_ms)
        speed = clock.speed(video_s)
        if number == winner:
            layer = _tone(240.0 * speed, 0.200, 0.40, 0.075)
        else:
            layer = _tone(180.0 * speed, 0.200, 0.40, 0.075)
        _place_at(buf, video_s, layer)


def _place_crowd_taps(buf: np.ndarray, lane: LaneTimeline, clock: TimeMap, number: int) -> None:
    """A sample of a crowd's bounces as short taps, at most a few dozen a second.

    Race-time spacing, so slow motion spreads the taps out and lowers them like
    the single-ball hits.
    """
    if not any(count > _CROWD for count in lane.counts):
        return
    rng = np.random.default_rng(1000 + number)
    top = crowd_taps_per_s(1e30)
    ms = 0.0
    while True:
        ms += float(rng.exponential(1000.0 / top))
        if ms >= lane.finish_ms:
            return
        at = int(ms)
        keep = float(rng.random())
        detune = float(rng.uniform(-_TAP_SPREAD, _TAP_SPREAD))
        level = float(rng.uniform(0.55, 1.0))
        if lane.count_at(at) <= _CROWD or keep * top > crowd_taps_per_s(lane.hit_rate_at(at)):
            continue
        video_s = clock.video_s(at)
        freq = hit_hz(lane.damage_per_hit_at(at), clock.speed(video_s)) * 2.0 ** (detune / 12.0)
        _place_at(buf, video_s, _tone(freq, 0.060, _TAP_AMP * level, 0.016))
