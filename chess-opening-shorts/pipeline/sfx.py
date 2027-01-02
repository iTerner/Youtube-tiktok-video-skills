from __future__ import annotations

from pathlib import Path
import numpy as np
import soundfile as sf

SR = 48000
SFX_KINDS = ("move", "capture", "check", "banner", "rewind", "mate_boom", "brilliant", "blunder")


def _wood_clack(dur: float = 0.09, base_hz: float = 340.0, snap: float = 0.45) -> np.ndarray:
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    rng = np.random.default_rng(11)
    body = np.sin(2 * np.pi * base_hz * t) * np.exp(-t * 55.0)
    wood2 = 0.55 * np.sin(2 * np.pi * (base_hz * 2.35) * t) * np.exp(-t * 90.0)
    click = rng.normal(0, 1, len(t)) * np.exp(-t * 220.0) * snap
    sig = body + wood2 + click
    return (sig / max(1e-6, np.max(np.abs(sig))) * 0.85).astype(np.float32)


def _capture_thud() -> np.ndarray:
    dur = 0.22
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    rng = np.random.default_rng(22)
    thud = np.sin(2 * np.pi * (150 * np.exp(-t * 9) + 55) * t) * np.exp(-t * 22.0)
    crack = rng.normal(0, 1, len(t)) * np.exp(-t * 140.0) * 0.65
    whoosh = rng.normal(0, 1, len(t)) * np.sin(np.pi * np.clip(t / dur, 0, 1)) * 0.12
    sig = thud + crack + whoosh
    return (sig / max(1e-6, np.max(np.abs(sig))) * 0.92).astype(np.float32)


def _check_sting() -> np.ndarray:
    dur = 0.28
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    sig = (
        0.6 * np.sin(2 * np.pi * 880 * t)
        + 0.35 * np.sin(2 * np.pi * 1318.5 * t)
        + 0.25 * np.sin(2 * np.pi * 1760 * t)
    ) * np.exp(-t * 14.0)
    return (sig / max(1e-6, np.max(np.abs(sig))) * 0.65).astype(np.float32)


def _banner_whoosh() -> np.ndarray:
    dur = 0.18
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    rng = np.random.default_rng(33)
    noise = rng.normal(0, 1, len(t))
    # Simple moving-average lowpass for soft air whoosh
    kernel = np.ones(18) / 18.0
    smooth = np.convolve(noise, kernel, mode="same")
    env = np.sin(np.pi * t / dur) ** 1.6
    sig = smooth * env
    return (sig / max(1e-6, np.max(np.abs(sig))) * 0.55).astype(np.float32)


def _rewind_sweep() -> np.ndarray:
    dur = 0.38
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    rng = np.random.default_rng(55)
    noise = rng.normal(0, 1, len(t))
    # Smooth rising air-whoosh (band-limited noise, zero cartoon sine chirp)
    low_k = np.ones(14) / 14.0
    hi_k = np.ones(4) / 4.0
    whoosh_body = np.convolve(noise, low_k, mode="same")
    whoosh_air = np.convolve(noise, hi_k, mode="same") - whoosh_body
    # Asymmetric swell peaking at 62% of duration for reverse-pull feel
    u = np.clip(t / dur, 0.0, 1.0)
    env = np.where(u < 0.62, (u / 0.62) ** 1.35, ((1.0 - u) / 0.38) ** 1.8)
    whoosh = (0.72 * whoosh_body + 0.45 * whoosh_air * u) * env
    # Subtle soft wooden settle click near the end of the slide (~0.28s)
    t_settle = np.maximum(0.0, t - 0.27)
    settle_mask = (t >= 0.27).astype(np.float64)
    settle = (
        0.26 * np.sin(2 * np.pi * 310.0 * t_settle) * np.exp(-t_settle * 65.0)
        + 0.14 * rng.normal(0, 1, len(t)) * np.exp(-t_settle * 240.0)
    ) * settle_mask
    sig = whoosh + settle
    return (sig / max(1e-6, np.max(np.abs(sig))) * 0.62).astype(np.float32)


def _mate_boom() -> np.ndarray:
    dur = 2.1
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    rng = np.random.default_rng(44)
    # 35-65 Hz sub-bass drop matching reference spectrogram
    freq = 68.0 * np.exp(-t * 2.2) + 34.0
    phase = 2 * np.pi * np.cumsum(freq) / SR
    sub = np.sin(phase) * np.exp(-t * 1.45)
    impact = rng.normal(0, 1, len(t)) * np.exp(-t * 45.0) * 0.75
    slam = np.sin(2 * np.pi * 180 * t) * np.exp(-t * 28.0) * 0.5
    sig = sub + impact + slam
    return (sig / max(1e-6, np.max(np.abs(sig))) * 0.95).astype(np.float32)


def _brilliant_chime() -> np.ndarray:
    dur = 0.42
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    # Note 1: bright crystalline C6 (1046.5 Hz) bell with crisp harmonics
    att1 = np.clip(t / 0.003, 0.0, 1.0)
    env1 = att1 * np.exp(-t * 9.5)
    note1 = (
        0.70 * np.sin(2 * np.pi * 1046.5 * t)
        + 0.35 * np.sin(2 * np.pi * 2093.0 * t)
        + 0.20 * np.sin(2 * np.pi * 3139.5 * t)
        + 0.12 * np.sin(2 * np.pi * 4186.0 * t)
    ) * env1

    # Note 2: rising G6 (1568.0 Hz) + major-9th shimmer (D7 2349.3 Hz, G7 3136.0 Hz)
    t2 = np.maximum(0.0, t - 0.085)
    mask2 = (t >= 0.085).astype(np.float64)
    att2 = np.clip(t2 / 0.003, 0.0, 1.0)
    env2 = mask2 * att2 * np.exp(-t2 * 8.0)
    shimmer = 0.15 * np.sin(2 * np.pi * 4704.0 * t2) * np.exp(-t2 * 12.0) * mask2
    note2 = (
        0.75 * np.sin(2 * np.pi * 1568.0 * t2)
        + 0.35 * np.sin(2 * np.pi * 2349.3 * t2)
        + 0.25 * np.sin(2 * np.pi * 3136.0 * t2)
    ) * env2 + shimmer

    sig = note1 + note2
    return (sig / max(1e-6, np.max(np.abs(sig))) * 0.72).astype(np.float32)


def _blunder_buzz() -> np.ndarray:
    dur = 0.26
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    # Low descending minor-second blunder buzz/thud (220 Hz -> 155 Hz)
    freq = np.linspace(220.0, 155.0, len(t))
    phase = 2 * np.pi * np.cumsum(freq) / SR
    minor_second_phase = 2 * np.pi * np.cumsum(freq * 1.059463) / SR
    buzz = (
        0.65 * np.sin(phase)
        + 0.35 * np.sin(minor_second_phase)
        + 0.30 * np.sin(2 * phase)
        + 0.18 * np.sin(3 * phase)
    )
    thud = 0.55 * np.sin(2 * np.pi * 92.0 * t) * np.exp(-t * 28.0)
    att = np.clip(t / 0.004, 0.0, 1.0)
    rel = np.clip((dur - t) / 0.018, 0.0, 1.0)
    env = att * rel * np.exp(-t * 9.5)
    sig = buzz * env + thud * att
    return (sig / max(1e-6, np.max(np.abs(sig))) * 0.78).astype(np.float32)


def generate_sfx_bank(out_dir: Path) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    makers = {
        "move": _wood_clack,
        "capture": _capture_thud,
        "check": _check_sting,
        "banner": _banner_whoosh,
        "rewind": _rewind_sweep,
        "mate_boom": _mate_boom,
        "brilliant": _brilliant_chime,
        "blunder": _blunder_buzz,
    }
    paths: dict[str, Path] = {}
    for kind, fn in makers.items():
        p = out_dir / f"{kind}.wav"
        if not p.exists():
            sf.write(str(p), fn(), SR, subtype="PCM_16")
        paths[kind] = p
    return paths
