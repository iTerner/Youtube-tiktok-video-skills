"""Musical timbre score engine, 7-type tactile SFX bus, and -16 LUFS mastering."""

from __future__ import annotations

import json
import math
from pathlib import Path
import subprocess
import tempfile
import wave

import numpy as np

from studio_v3.config import StudioConfig

VALID_SFX_KINDS = frozenset(
    {"tick", "whoosh", "riser", "thud", "chime", "clack", "data_pulse"}
)

# Harmonic chord voicings (Hz)
_CHORDS: dict[str, tuple[tuple[float, ...], ...]] = {
    "curious": (
        # Cmaj9: C3, G3, B3, D4, E4
        (130.81, 196.00, 246.94, 293.66, 329.63),
        # Em9: E3, B3, D4, F#4, G4
        (164.81, 246.94, 293.66, 369.99, 392.00),
    ),
    "tension": (
        # Am11: A2, E3, G3, C4, D4
        (110.00, 164.81, 196.00, 261.63, 293.66),
        # Dsus2: D3, A3, E4, A4
        (146.83, 220.00, 329.63, 440.00),
    ),
    "resolve": (
        # Fmaj9: F2, C3, E3, G3, A3, C4
        (87.31, 130.81, 164.81, 196.00, 220.00, 261.63),
        # Cmaj9 wide: C2, G2, C3, E3, B3, D4, G4
        (65.41, 98.00, 130.81, 164.81, 246.94, 293.66, 392.00),
    ),
}

_ARP_NOTES: dict[str, tuple[float, ...]] = {
    "curious": (261.63, 329.63, 392.00, 493.88, 587.33, 659.25),
    "tension": (220.00, 261.63, 293.66, 329.63, 392.00, 440.00),
    "resolve": (261.63, 329.63, 392.00, 523.25, 587.33, 783.99),
}

_SUB_ROOTS: dict[str, tuple[float, float]] = {
    "curious": (65.41, 82.41),   # C2, E2
    "tension": (55.00, 73.42),   # A1, D2
    "resolve": (87.31, 65.41),   # F2, C2
}


def _role_to_mood(role: str, is_climax: bool = False) -> str:
    if is_climax:
        return "resolve"
    r = (role or "dig").strip().lower()
    if r == "wall":
        return "tension"
    if r in ("revelation", "climax", "payoff"):
        return "resolve"
    return "curious"


def _moving_average(x: np.ndarray, win: int) -> np.ndarray:
    """Fast O(N) boxcar moving average along axis 0."""
    n = len(x)
    if win <= 1 or n == 0:
        return x.copy()
    win = min(win, n)
    pad_left = win // 2
    pad_right = win - 1 - pad_left
    padded = np.pad(x.astype(np.float64), (pad_left, pad_right), mode="edge")
    cs = np.concatenate(([0.0], np.cumsum(padded)))
    return ((cs[win:] - cs[:-win]) / float(win)).astype(np.float32)


def _rms_normalize(
    audio: np.ndarray,
    target_rms: float = 0.18,
    peak_ceiling: float = 0.92,
) -> np.ndarray:
    """RMS-normalize stereo float32 audio with soft peak limiting."""
    out = np.nan_to_num(audio.astype(np.float32, copy=False), nan=0.0, posinf=0.0, neginf=0.0)
    if out.size == 0:
        return out
    rms = float(np.sqrt(np.mean(out.astype(np.float64) ** 2)))
    if rms < 1e-9:
        return np.zeros_like(out, dtype=np.float32)
    out = out * float(target_rms / rms)
    peak = float(np.max(np.abs(out)))
    if peak > peak_ceiling:
        # Soft-clip headroom above ceiling
        scale = peak_ceiling / peak
        out = (np.tanh(out * (1.15 * scale)) / np.tanh(1.15) * peak_ceiling).astype(np.float32)
    return out.astype(np.float32)


def _apply_fades(audio: np.ndarray, sr: int, fade_in_s: float = 0.35, fade_out_s: float = 0.70) -> np.ndarray:
    n = audio.shape[0]
    if n == 0:
        return audio
    fi = min(int(round(fade_in_s * sr)), n // 3)
    fo = min(int(round(fade_out_s * sr)), n // 3)
    if fi > 1:
        ramp = 0.5 * (1.0 - np.cos(np.linspace(0.0, math.pi, fi, dtype=np.float32)))
        audio[:fi] *= ramp[:, None]
    if fo > 1:
        ramp = 0.5 * (1.0 + np.cos(np.linspace(0.0, math.pi, fo, dtype=np.float32)))
        audio[-fo:] *= ramp[:, None]
    return audio


def _felt_piano_chord(
    n_samples: int,
    sr: int,
    freqs: tuple[float, ...],
    rng: np.random.Generator,
) -> np.ndarray:
    """Warm felt-piano / mellow FM-rhodes chord with hammer attack and stereo detune."""
    if n_samples <= 0 or not freqs:
        return np.zeros((max(0, n_samples), 2), dtype=np.float32)

    t = np.arange(n_samples, dtype=np.float64) / float(sr)
    dur = n_samples / float(sr)

    # Smooth note envelope: 14 ms felt attack + gentle tail release
    atk_n = min(max(1, int(round(0.014 * sr))), n_samples)
    rel_n = min(max(1, int(round(min(0.28, dur * 0.25) * sr))), n_samples)
    env_gate = np.ones(n_samples, dtype=np.float64)
    env_gate[:atk_n] = 0.5 * (1.0 - np.cos(np.linspace(0.0, math.pi, atk_n)))
    env_gate[-rel_n:] *= 0.5 * (1.0 + np.cos(np.linspace(0.0, math.pi, rel_n)))

    # Soft felt hammer transient (low-passed noise burst)
    hammer_n = min(int(round(0.045 * sr)), n_samples)
    hammer_noise = rng.standard_normal(hammer_n).astype(np.float32)
    hammer_lp = _moving_average(hammer_noise, max(4, sr // 1400)).astype(np.float64)
    hammer_env = np.exp(-np.arange(hammer_n, dtype=np.float64) / (0.009 * sr))
    hammer = np.zeros(n_samples, dtype=np.float64)
    hammer[:hammer_n] = hammer_lp * hammer_env * 0.14

    left = hammer.copy()
    right = hammer.copy()
    chorus_lfo = 0.0014 * np.sin(2.0 * math.pi * 0.35 * t)

    n_voices = len(freqs)
    for idx, f0 in enumerate(freqs):
        # Slight stereo pan spread across chord voicings
        pan = -0.35 + 0.70 * (idx / max(1, n_voices - 1))
        g_l = math.cos((pan + 1.0) * math.pi * 0.25)
        g_r = math.sin((pan + 1.0) * math.pi * 0.25)

        # Frequency-dependent felt decay (higher notes decay slightly faster)
        base_tau = max(0.85, 2.6 * (220.0 / max(80.0, f0)) ** 0.35)

        # Gentle stereo detune for width
        f_l = f0 * 0.9983
        f_r = f0 * 1.0017
        phase_l = 2.0 * math.pi * f_l * t + chorus_lfo
        phase_r = 2.0 * math.pi * f_r * t - chorus_lfo

        # Mellow FM-rhodes tine shimmer on attack
        fm_idx = 0.38 * np.exp(-t / 0.16)
        v_l = np.sin(phase_l + fm_idx * np.sin(2.0 * phase_l)) * np.exp(-t / base_tau)
        v_r = np.sin(phase_r + fm_idx * np.sin(2.0 * phase_r)) * np.exp(-t / base_tau)

        # Decaying warm overtones (2nd, 3rd, 4th)
        v_l += 0.34 * np.sin(2.0 * phase_l) * np.exp(-t / (base_tau * 0.52))
        v_r += 0.34 * np.sin(2.0 * phase_r) * np.exp(-t / (base_tau * 0.52))
        v_l += 0.14 * np.sin(3.0 * phase_l) * np.exp(-t / (base_tau * 0.28))
        v_r += 0.14 * np.sin(3.0 * phase_r) * np.exp(-t / (base_tau * 0.28))
        v_l += 0.05 * np.sin(4.0 * phase_l) * np.exp(-t / (base_tau * 0.14))
        v_r += 0.05 * np.sin(4.0 * phase_r) * np.exp(-t / (base_tau * 0.14))

        left += v_l * g_l
        right += v_r * g_r

    norm = 1.0 / max(1.0, math.sqrt(n_voices) * 1.45)
    stereo = np.stack([left * env_gate * norm, right * env_gate * norm], axis=1)
    return stereo.astype(np.float32)


def _karplus_strong_pluck(
    n_samples: int,
    sr: int,
    freq: float,
    rng: np.random.Generator,
    damping: float = 0.993,
) -> np.ndarray:
    """Fast period-block Karplus-Strong filtered plucked note (pure NumPy)."""
    if n_samples <= 0:
        return np.zeros(0, dtype=np.float32)
    period = max(2, int(round(sr / max(40.0, freq))))
    # Warm low-passed initial burst
    burst = rng.standard_normal(period).astype(np.float32)
    burst = _moving_average(burst, max(3, period // 12))
    burst -= float(np.mean(burst))
    peak = float(np.max(np.abs(burst)))
    if peak > 1e-6:
        burst /= peak

    out = np.zeros(n_samples, dtype=np.float32)
    head = min(period, n_samples)
    out[:head] = burst[:head]

    buf = burst.astype(np.float64)
    pos = period
    while pos < n_samples:
        # Two-point low-pass Karplus-Strong filter across the full period
        buf = damping * 0.5 * (buf + np.roll(buf, 1))
        end = min(pos + period, n_samples)
        out[pos:end] = buf[: end - pos].astype(np.float32)
        pos = end

    # Gentle attack & release to avoid clicks
    atk = min(max(1, int(round(0.004 * sr))), n_samples)
    rel = min(max(1, int(round(0.06 * sr))), n_samples)
    out[:atk] *= np.linspace(0.0, 1.0, atk, dtype=np.float32)
    out[-rel:] *= np.linspace(1.0, 0.0, rel, dtype=np.float32)
    return out


def _plucked_arpeggio(
    n_samples: int,
    sr: int,
    beat_spans: list[dict],
    is_short: bool,
    rng: np.random.Generator,
) -> np.ndarray:
    """Pacing-aware plucked arpeggio layer reacting to beat roles and pause_after_s."""
    out = np.zeros((n_samples, 2), dtype=np.float32)
    if n_samples <= 0:
        return out

    dur_s = n_samples / float(sr)
    t_cur = 0.15
    note_idx = 0

    while t_cur < dur_s - 0.15:
        span = _span_at_time(beat_spans, t_cur)
        role = str(span.get("role", "dig")).lower() if span else "dig"
        is_climax = bool(span.get("climax", False)) if span else False
        pause_after = float(span.get("pause_after_s", 0.0)) if span else 0.0
        span_end = float(span.get("end", dur_s)) if span else dur_s

        in_pause_room = pause_after > 0.05 and t_cur >= (span_end - pause_after)
        mood = _role_to_mood(role, is_climax=is_climax)
        notes = _ARP_NOTES[mood]
        freq = notes[note_idx % len(notes)]

        if in_pause_room:
            # Gently settle during cognitive-load breathing rooms
            step_s = 0.68 if not is_short else 0.55
            gain = 0.20
            note_dur_s = 0.95
        elif is_climax or role in ("climax", "dig"):
            # Add gentle forward momentum during climax / dig runs
            step_s = 0.24 if is_short else 0.30
            gain = 0.34
            note_dur_s = 0.65
        else:
            step_s = 0.34 if is_short else 0.44
            gain = 0.28
            note_dur_s = 0.80

        pluck_n = min(int(round(note_dur_s * sr)), n_samples - int(round(t_cur * sr)))
        if pluck_n > 16:
            pluck = _karplus_strong_pluck(pluck_n, sr, freq, rng, damping=0.992)
            # Alternate stereo pan gently
            pan = -0.32 if (note_idx % 2 == 0) else 0.32
            g_l = math.cos((pan + 1.0) * math.pi * 0.25) * gain
            g_r = math.sin((pan + 1.0) * math.pi * 0.25) * gain
            start_i = int(round(t_cur * sr))
            end_i = start_i + pluck_n
            out[start_i:end_i, 0] += pluck * g_l
            out[start_i:end_i, 1] += pluck * g_r

        t_cur += step_s
        note_idx += 1

    return out


def _sub_pulse(
    n_samples: int,
    sr: int,
    beat_spans: list[dict],
    bpm: float = 112.0,
) -> np.ndarray:
    """Clean, warm low-register rhythmic sub-bass pulse for Shorts."""
    out = np.zeros((n_samples, 2), dtype=np.float32)
    if n_samples <= 0:
        return out

    beat_s = 60.0 / bpm
    dur_s = n_samples / float(sr)
    pulse_idx = 0
    t_cur = 0.0

    while t_cur < dur_s:
        span = _span_at_time(beat_spans, t_cur)
        role = str(span.get("role", "hook")).lower() if span else "hook"
        is_climax = bool(span.get("climax", False)) if span else False
        mood = _role_to_mood(role, is_climax=is_climax)
        root_pair = _SUB_ROOTS[mood]
        freq = root_pair[(pulse_idx // 4) % 2]

        start_i = int(round(t_cur * sr))
        pulse_n = min(int(round(beat_s * 0.92 * sr)), n_samples - start_i)
        if pulse_n > 8:
            t = np.arange(pulse_n, dtype=np.float64) / float(sr)
            env = (1.0 - np.exp(-t / 0.012)) * np.exp(-t / 0.20)
            # Soft tail fade
            rel = min(int(round(0.025 * sr)), pulse_n)
            env[-rel:] *= np.linspace(1.0, 0.0, rel)
            accent = 1.0 if (pulse_idx % 2 == 0) else 0.72
            wave_sub = (
                np.sin(2.0 * math.pi * freq * t)
                + 0.18 * np.sin(2.0 * math.pi * 2.0 * freq * t)
            ) * env * (0.32 * accent)
            w32 = wave_sub.astype(np.float32)
            out[start_i : start_i + pulse_n, 0] += w32
            out[start_i : start_i + pulse_n, 1] += w32

        t_cur += beat_s
        pulse_idx += 1

    return out


def _span_at_time(beat_spans: list[dict], t_s: float) -> dict | None:
    if not beat_spans:
        return None
    for sp in beat_spans:
        if float(sp.get("start", 0.0)) <= t_s < float(sp.get("end", 0.0)):
            return sp
    if t_s < float(beat_spans[0].get("start", 0.0)):
        return beat_spans[0]
    return beat_spans[-1]


def _build_climax_envelope(n_samples: int, sr: int, beat_spans: list[dict]) -> np.ndarray:
    """0.75 s pre-climax breath duck followed by resolution swell."""
    env = np.ones(n_samples, dtype=np.float32)
    if n_samples <= 0 or not beat_spans:
        return env

    breath_s = 0.75
    swell_s = 0.65

    for sp in beat_spans:
        is_climax = bool(sp.get("climax", False)) or str(sp.get("role", "")).lower() == "climax"
        if not is_climax:
            continue
        start_s = float(sp.get("start", 0.0))
        end_s = float(sp.get("end", start_s + 2.0))

        # 0.75 s pre-climax breath duck right before climax start
        duck_start_i = max(0, int(round((start_s - breath_s) * sr)))
        duck_end_i = min(n_samples, int(round(start_s * sr)))
        if duck_end_i > duck_start_i:
            m = duck_end_i - duck_start_i
            x = np.linspace(0.0, 1.0, m, dtype=np.float32)
            # Smoothly dip down to 0.25 (~ -12 dB) right at climax entrance
            curve = 1.0 - 0.75 * (0.5 * (1.0 - np.cos(math.pi * x)))
            env[duck_start_i:duck_end_i] = np.minimum(env[duck_start_i:duck_end_i], curve)

        # Lush resolution swell right on climax entrance
        sw_start_i = max(0, int(round(start_s * sr)))
        sw_end_i = min(n_samples, int(round((start_s + swell_s) * sr)))
        if sw_end_i > sw_start_i:
            m = sw_end_i - sw_start_i
            x = np.linspace(0.0, 1.0, m, dtype=np.float32)
            curve = 0.25 + 1.03 * (0.5 * (1.0 - np.cos(math.pi * x)))
            env[sw_start_i:sw_end_i] = curve

        # Sustained elevated warmth through climax beat
        hold_end_i = min(n_samples, int(round(end_s * sr)))
        if hold_end_i > sw_end_i:
            env[sw_end_i:hold_end_i] = np.maximum(env[sw_end_i:hold_end_i], 1.15)

    return env


def _read_wav_stereo(path: Path, target_sr: int) -> np.ndarray:
    """Read PCM WAV (mono or stereo, 8/16/24/32-bit) as float32 stereo at target_sr."""
    with wave.open(str(path), "rb") as wf:
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        src_sr = wf.getframerate()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)

    if n_frames == 0:
        return np.zeros((0, 2), dtype=np.float32)

    if sampwidth == 1:
        data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif sampwidth == 2:
        data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sampwidth == 3:
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3)
        signed = (
            b[:, 0].astype(np.int32)
            | (b[:, 1].astype(np.int32) << 8)
            | (b[:, 2].astype(np.int32) << 16)
        )
        signed = np.where(signed >= 0x800000, signed - 0x1000000, signed)
        data = signed.astype(np.float32) / 8388608.0
    elif sampwidth == 4:
        data = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
    else:
        raise ValueError(f"Unsupported WAV sample width: {sampwidth}")

    data = data.reshape(-1, n_channels)
    if n_channels == 1:
        stereo = np.repeat(data, 2, axis=1)
    elif n_channels >= 2:
        stereo = data[:, :2]
    else:
        raise ValueError(f"Unsupported channel count: {n_channels}")

    if src_sr != target_sr and len(stereo) > 1:
        dst_len = max(1, int(round(len(stereo) * target_sr / float(src_sr))))
        x_old = np.linspace(0.0, 1.0, len(stereo), dtype=np.float64)
        x_new = np.linspace(0.0, 1.0, dst_len, dtype=np.float64)
        left = np.interp(x_new, x_old, stereo[:, 0]).astype(np.float32)
        right = np.interp(x_new, x_old, stereo[:, 1]).astype(np.float32)
        stereo = np.stack([left, right], axis=1)

    return stereo.astype(np.float32)


def _write_wav_stereo_16(path: Path, audio: np.ndarray, sr: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(audio, -1.0, 1.0)
    pcm = np.round(clipped * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def _loop_stem(stem: np.ndarray, n_samples: int, sr: int) -> np.ndarray:
    """Loop a stereo stem seamlessly to n_samples with short crossfade at seams."""
    if len(stem) == 0:
        return np.zeros((n_samples, 2), dtype=np.float32)
    if len(stem) >= n_samples:
        return stem[:n_samples].copy()

    xfade = min(int(round(0.15 * sr)), len(stem) // 4)
    out = np.zeros((n_samples, 2), dtype=np.float32)
    pos = 0
    step = max(1, len(stem) - xfade)
    first = True
    while pos < n_samples:
        chunk_len = min(len(stem), n_samples - pos)
        chunk = stem[:chunk_len].copy()
        if not first and xfade > 1 and chunk_len >= xfade:
            fade_in = np.linspace(0.0, 1.0, xfade, dtype=np.float32)[:, None]
            fade_out = 1.0 - fade_in
            out[pos : pos + xfade] = out[pos : pos + xfade] * fade_out + chunk[:xfade] * fade_in
            out[pos + xfade : pos + chunk_len] = chunk[xfade:]
        else:
            out[pos : pos + chunk_len] = chunk
        pos += step
        first = False
    return out


def _build_score_from_stems(
    n_samples: int,
    sr: int,
    beat_spans: list[dict],
    stems_dir: Path,
) -> np.ndarray | None:
    moods = ("curious", "tension", "resolve")
    paths = {m: stems_dir / f"{m}.wav" for m in moods}
    if not all(p.is_file() for p in paths.values()):
        return None

    stems = {m: _loop_stem(_read_wav_stereo(p, sr), n_samples, sr) for m, p in paths.items()}
    weights = {m: np.zeros(n_samples, dtype=np.float32) for m in moods}

    if not beat_spans:
        weights["curious"][:] = 1.0
    else:
        for sp in beat_spans:
            mood = _role_to_mood(str(sp.get("role", "dig")), bool(sp.get("climax", False)))
            s_i = max(0, min(n_samples, int(round(float(sp.get("start", 0.0)) * sr))))
            e_i = max(s_i, min(n_samples, int(round(float(sp.get("end", n_samples / sr)) * sr))))
            weights[mood][s_i:e_i] = 1.0
        # Fill any uncovered gaps with curious
        covered = weights["curious"] + weights["tension"] + weights["resolve"]
        weights["curious"] = np.where(covered < 0.5, 1.0, weights["curious"])

    # Smooth crossfades across mood transitions (~0.45 s)
    smooth_win = max(1, int(round(0.45 * sr)))
    for m in moods:
        weights[m] = _moving_average(weights[m], smooth_win)

    total_w = np.maximum(1e-6, weights["curious"] + weights["tension"] + weights["resolve"])
    mix = np.zeros((n_samples, 2), dtype=np.float32)
    for m in moods:
        mix += stems[m] * (weights[m] / total_w)[:, None]
    return mix


def build_musical_score(
    n_samples: int,
    sr: int,
    beat_spans: list[dict],
    *,
    is_short: bool = False,
    stems_dir: Path | None = None,
) -> np.ndarray:
    """Synthesize a beat-reactive musical score (felt piano, arpeggios, optional sub pulse/stems).

    Returns an RMS-normalized ``float32`` stereo array of shape ``(n_samples, 2)``.
    """
    if n_samples <= 0:
        return np.zeros((0, 2), dtype=np.float32)

    if stems_dir is not None:
        stem_mix = _build_score_from_stems(n_samples, sr, beat_spans, Path(stems_dir))
        if stem_mix is not None:
            stem_mix *= _build_climax_envelope(n_samples, sr, beat_spans)[:, None]
            stem_mix = _apply_fades(stem_mix, sr)
            return _rms_normalize(stem_mix, target_rms=0.18)

    rng = np.random.default_rng(42)
    score = np.zeros((n_samples, 2), dtype=np.float32)
    dur_s = n_samples / float(sr)

    # 1. Warm felt-piano / mellow FM-rhodes harmonic chord progression
    chord_step_s = 2.0 if is_short else 3.0
    t_cur = 0.0
    chord_idx = 0
    while t_cur < dur_s:
        span = _span_at_time(beat_spans, t_cur)
        role = str(span.get("role", "dig")).lower() if span else "dig"
        is_climax = bool(span.get("climax", False)) if span else False
        mood = _role_to_mood(role, is_climax=is_climax)

        voicings = _CHORDS[mood]
        freqs = voicings[chord_idx % len(voicings)]

        # Overlap chords slightly for lush legato sustain
        chord_len_s = min(chord_step_s + 0.45, dur_s - t_cur)
        start_i = int(round(t_cur * sr))
        chord_n = min(int(round(chord_len_s * sr)), n_samples - start_i)
        if chord_n > 16:
            chord_audio = _felt_piano_chord(chord_n, sr, freqs, rng)
            score[start_i : start_i + chord_n] += chord_audio * 0.78

        t_cur += chord_step_s
        chord_idx += 1

    # 2. Pacing-aware plucked arpeggio layer
    score += _plucked_arpeggio(n_samples, sr, beat_spans, is_short=is_short, rng=rng) * 0.55

    # 3. Shorts rhythmic sub-bass pulse + subtle pre-climax air riser
    if is_short:
        score += _sub_pulse(n_samples, sr, beat_spans, bpm=112.0) * 0.65
        for sp in beat_spans:
            if bool(sp.get("climax", False)) or str(sp.get("role", "")).lower() == "climax":
                riser_start = max(0.0, float(sp.get("start", 0.0)) - 0.75)
                riser_audio = _sfx_riser(sr, rng, dur_s=0.75) * 0.18
                s_i = int(round(riser_start * sr))
                e_i = min(n_samples, s_i + len(riser_audio))
                if e_i > s_i:
                    score[s_i:e_i] += riser_audio[: e_i - s_i]

    # 4. 0.75 s pre-climax breath duck & resolution swell
    climax_env = _build_climax_envelope(n_samples, sr, beat_spans)
    score *= climax_env[:, None]

    # 5. Smooth fade-in/out & RMS normalization
    score = _apply_fades(score, sr, fade_in_s=0.35, fade_out_s=0.75)
    return _rms_normalize(score, target_rms=0.18)


# ---------------------------------------------------------------------------
# 7 Tactile Animation-Synced SFX Generators
# ---------------------------------------------------------------------------

def _sfx_tick(sr: int, rng: np.random.Generator) -> np.ndarray:
    """Crisp mechanical UI tick (~30 ms)."""
    n = max(16, int(round(0.032 * sr)))
    t = np.arange(n, dtype=np.float64) / float(sr)
    tone = (
        np.sin(2.0 * math.pi * 2100.0 * t)
        + 0.45 * np.sin(2.0 * math.pi * 3450.0 * t)
    ) * np.exp(-t / 0.0045)
    click = rng.standard_normal(n) * np.exp(-t / 0.0018) * 0.35
    sig = (tone + click) * (1.0 - np.exp(-t / 0.0005))
    return np.stack([sig, sig * 0.96], axis=1).astype(np.float32)


def _sfx_whoosh(sr: int, rng: np.random.Generator) -> np.ndarray:
    """Silky stereo air sweep (~0.36 s)."""
    n = max(64, int(round(0.36 * sr)))
    t = np.arange(n, dtype=np.float64) / float(sr)
    u = t / (n / float(sr))
    noise = rng.standard_normal(n).astype(np.float32)
    # Multi-band smoothed air texture modulated by sweeping carrier
    air = _moving_average(noise, max(3, sr // 2200)).astype(np.float64)
    air -= _moving_average(air.astype(np.float32), max(8, sr // 450)).astype(np.float64)
    sweep_hz = 260.0 + 1150.0 * np.sin(math.pi * u) ** 1.6
    phase = 2.0 * math.pi * np.cumsum(sweep_hz) / float(sr)
    shimmer = 0.22 * np.sin(phase)
    env = np.sin(math.pi * u) ** 1.4
    sig = (air * 2.4 + shimmer) * env
    # Gentle L->R stereo sweep
    pan = -0.45 + 0.90 * u
    left = sig * np.cos((pan + 1.0) * math.pi * 0.25)
    right = sig * np.sin((pan + 1.0) * math.pi * 0.25)
    return np.stack([left, right], axis=1).astype(np.float32)


def _sfx_riser(sr: int, rng: np.random.Generator, dur_s: float = 0.85) -> np.ndarray:
    """Filtered upward harmonic + air sweep into reveals."""
    n = max(64, int(round(dur_s * sr)))
    t = np.arange(n, dtype=np.float64) / float(sr)
    u = t / max(1e-6, dur_s)
    # Exponentially rising harmonic shimmer
    f_sweep = 180.0 * (4.5 ** u)
    phase = 2.0 * math.pi * np.cumsum(f_sweep) / float(sr)
    tonal = (0.55 * np.sin(phase) + 0.25 * np.sin(2.0 * phase)) * (u ** 1.8)
    # Filtered rising air
    noise = rng.standard_normal(n).astype(np.float32)
    air = _moving_average(noise, max(3, sr // 3200)).astype(np.float64) * (u ** 2.1) * 1.4
    # Crisp release on final 25 ms so it lands cleanly without clicking
    rel = min(int(round(0.025 * sr)), n)
    env = np.ones(n, dtype=np.float64)
    env[-rel:] = np.linspace(1.0, 0.0, rel)
    sig_l = (tonal + air) * env
    sig_r = (0.95 * np.sin(phase * 1.003) * (u ** 1.8) * 0.55 + air * 0.95) * env
    return np.stack([sig_l, sig_r], axis=1).astype(np.float32)


def _sfx_thud(sr: int, rng: np.random.Generator) -> np.ndarray:
    """Muted low-end impact for wall / error breaks (~0.28 s)."""
    n = max(64, int(round(0.28 * sr)))
    t = np.arange(n, dtype=np.float64) / float(sr)
    # Pitch-dropping sub body 135 Hz -> 42 Hz
    f_inst = 42.0 + 93.0 * np.exp(-t / 0.032)
    phase = 2.0 * math.pi * np.cumsum(f_inst) / float(sr)
    body = np.sin(phase) * np.exp(-t / 0.075)
    # Muted low-passed transient knock
    knock_raw = rng.standard_normal(n).astype(np.float32)
    knock = _moving_average(knock_raw, max(6, sr // 900)).astype(np.float64) * np.exp(-t / 0.015) * 0.55
    sig = (body + knock) * (1.0 - np.exp(-t / 0.002))
    return np.stack([sig, sig], axis=1).astype(np.float32)


def _sfx_chime(sr: int, rng: np.random.Generator) -> np.ndarray:
    """Glassy harmonic bell for climax / revelation (~1.05 s)."""
    del rng
    n = max(64, int(round(1.05 * sr)))
    t = np.arange(n, dtype=np.float64) / float(sr)
    atk = 1.0 - np.exp(-t / 0.004)
    # Glassy bell partials on C6 (1046.5 Hz) + fifth shimmer (1568 Hz)
    partials = (
        (1046.50, 1.00, 0.38),
        (1567.98, 0.45, 0.30),
        (2093.00, 0.32, 0.22),
        (2888.34, 0.16, 0.14),
        (4259.25, 0.08, 0.09),
    )
    left = np.zeros(n, dtype=np.float64)
    right = np.zeros(n, dtype=np.float64)
    for freq, amp, tau in partials:
        env = atk * np.exp(-t / tau)
        left += amp * np.sin(2.0 * math.pi * (freq * 0.9992) * t) * env
        right += amp * np.sin(2.0 * math.pi * (freq * 1.0008) * t) * env
    rel = min(int(round(0.05 * sr)), n)
    fade = np.linspace(1.0, 0.0, rel)
    left[-rel:] *= fade
    right[-rel:] *= fade
    return np.stack([left * 0.65, right * 0.65], axis=1).astype(np.float32)


def _sfx_clack(sr: int, rng: np.random.Generator) -> np.ndarray:
    """Crisp wooden/ivory collision burst for counting/collisions (~55 ms)."""
    n = max(32, int(round(0.055 * sr)))
    t = np.arange(n, dtype=np.float64) / float(sr)
    # Tight resonant wood/ivory formants + sharp impulse
    formant1 = np.sin(2.0 * math.pi * 920.0 * t) * np.exp(-t / 0.009)
    formant2 = 0.72 * np.sin(2.0 * math.pi * 2340.0 * t) * np.exp(-t / 0.0055)
    formant3 = 0.38 * np.sin(2.0 * math.pi * 4120.0 * t) * np.exp(-t / 0.0032)
    impulse = rng.standard_normal(n) * np.exp(-t / 0.0022) * 0.65
    sig = (formant1 + formant2 + formant3 + impulse) * (1.0 - np.exp(-t / 0.0004))
    return np.stack([sig, sig * 0.94], axis=1).astype(np.float32)


def _sfx_data_pulse(sr: int, rng: np.random.Generator) -> np.ndarray:
    """Subtle high-tech harmonic blip for matrix/attention updates (~125 ms)."""
    del rng
    n = max(32, int(round(0.125 * sr)))
    t = np.arange(n, dtype=np.float64) / float(sr)
    atk = 1.0 - np.exp(-t / 0.006)
    # Clean dual-tone harmonic micro-ping (F#5 + F#6 with subtle FM sparkle)
    mod = 0.30 * np.exp(-t / 0.025) * np.sin(2.0 * math.pi * 2220.0 * t)
    p1 = np.sin(2.0 * math.pi * 740.0 * t + mod) * np.exp(-t / 0.042)
    p2 = 0.48 * np.sin(2.0 * math.pi * 1480.0 * t) * np.exp(-t / 0.028)
    p3 = 0.20 * np.sin(2.0 * math.pi * 1110.0 * t) * np.exp(-t / 0.036)
    left = (p1 + p2 + 0.9 * p3) * atk
    right = (p1 * 0.95 + p2 * 1.05 + 1.1 * p3) * atk
    rel = min(int(round(0.015 * sr)), n)
    fade = np.linspace(1.0, 0.0, rel)
    left[-rel:] *= fade
    right[-rel:] *= fade
    return np.stack([left * 0.72, right * 0.72], axis=1).astype(np.float32)


_SFX_BUILDERS = {
    "tick": _sfx_tick,
    "whoosh": _sfx_whoosh,
    "riser": _sfx_riser,
    "thud": _sfx_thud,
    "chime": _sfx_chime,
    "clack": _sfx_clack,
    "data_pulse": _sfx_data_pulse,
}


def build_sfx_bus(n_samples: int, sr: int, cues: list[dict]) -> np.ndarray:
    """Render all animation-synced SFX cues into an RMS-normalized float32 stereo bus."""
    if n_samples <= 0:
        return np.zeros((0, 2), dtype=np.float32)

    bus = np.zeros((n_samples, 2), dtype=np.float32)
    if not cues:
        return bus

    rng = np.random.default_rng(1337)
    for cue in cues:
        kind = str(cue.get("kind", "")).strip().lower()
        if kind not in _SFX_BUILDERS:
            raise ValueError(
                f"Unknown SFX kind {kind!r}; expected one of {sorted(VALID_SFX_KINDS)}"
            )
        time_s = float(cue.get("time_s", 0.0))
        intensity = float(cue.get("intensity", 1.0))
        if intensity <= 0.0:
            continue

        start_i = int(round(time_s * sr))
        if start_i >= n_samples:
            continue

        clip = _SFX_BUILDERS[kind](sr, rng) * float(intensity)
        src_start = 0
        if start_i < 0:
            src_start = -start_i
            start_i = 0
        if src_start >= len(clip):
            continue

        avail = min(len(clip) - src_start, n_samples - start_i)
        if avail > 0:
            bus[start_i : start_i + avail] += clip[src_start : src_start + avail]

    return _rms_normalize(bus, target_rms=0.18)


# ---------------------------------------------------------------------------
# Speech-Ducking & -16 LUFS Mastering
# ---------------------------------------------------------------------------

def _speech_ducking_envelope(
    voice: np.ndarray,
    sr: int,
    duck_db: float = -2.5,
) -> np.ndarray:
    """Compute a smooth speech-ducking gain envelope (-2.5 dB while voice is active)."""
    n = voice.shape[0]
    if n == 0:
        return np.ones(0, dtype=np.float32)

    mono_sq = np.mean(voice.astype(np.float64) ** 2, axis=1)
    win = max(1, int(round(0.055 * sr)))
    rms_env = np.sqrt(np.maximum(0.0, _moving_average(mono_sq.astype(np.float32), win)))
    peak_rms = float(np.max(rms_env))
    if peak_rms < 1e-6:
        return np.ones(n, dtype=np.float32)

    # Voice activity ratio in [0, 1] above -34 dB relative to voice peak
    thresh = max(0.012, peak_rms * 0.04)
    activity = np.clip((rms_env - thresh * 0.5) / max(1e-6, thresh * 1.5), 0.0, 1.0).astype(
        np.float32
    )
    # Smooth release/attack (~180 ms) so music breathes naturally around speech
    smooth_act = _moving_average(activity, max(1, int(round(0.18 * sr))))
    duck_gain = float(10.0 ** (duck_db / 20.0))
    return (1.0 - (1.0 - duck_gain) * smooth_act).astype(np.float32)


def master_final_audio(
    voice_wav: Path,
    beats_json: Path,
    sfx_cues_json: Path,
    dest_wav: Path,
    cfg: StudioConfig,
    *,
    is_short: bool = False,
    stems_dir: Path | None = None,
) -> Path:
    """Mix voice + speech-ducked musical score + SFX and master to -16 LUFS via ffmpeg."""
    voice_path = Path(voice_wav)
    beats_path = Path(beats_json)
    cues_path = Path(sfx_cues_json)
    out_path = Path(dest_wav)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    sr = int(cfg.voice.sample_rate)
    voice = _read_wav_stereo(voice_path, sr)
    n_samples = voice.shape[0]
    if n_samples == 0:
        raise ValueError(f"Input voice WAV is empty: {voice_path}")

    beat_spans: list[dict] = []
    if beats_path.is_file():
        raw_beats = json.loads(beats_path.read_text(encoding="utf-8"))
        if isinstance(raw_beats, list):
            beat_spans = raw_beats
    if not beat_spans:
        beat_spans = [
            {
                "id": "b1",
                "start": 0.0,
                "end": n_samples / float(sr),
                "role": "setup",
                "climax": False,
                "pause_after_s": 0.0,
            }
        ]

    cues: list[dict] = []
    if cues_path.is_file():
        raw_cues = json.loads(cues_path.read_text(encoding="utf-8"))
        if isinstance(raw_cues, list):
            cues = raw_cues

    score = build_musical_score(
        n_samples,
        sr,
        beat_spans,
        is_short=is_short,
        stems_dir=stems_dir,
    )
    sfx = build_sfx_bus(n_samples, sr, cues)

    # Apply -2.5 dB speech-ducking envelope to music bus
    duck_env = _speech_ducking_envelope(voice, sr, duck_db=-2.5)
    music_gain = float(10.0 ** (cfg.voice.music_db / 20.0))
    sfx_gain = float(10.0 ** (cfg.voice.sfx_db / 20.0))

    mix = voice + score * (duck_env[:, None] * music_gain) + sfx * sfx_gain
    peak = float(np.max(np.abs(mix)))
    if peak > 0.96:
        mix = (np.tanh(mix * (0.96 / peak) * 1.1) / np.tanh(1.1) * 0.96).astype(np.float32)

    target_lufs = float(cfg.voice.target_lufs)
    with tempfile.TemporaryDirectory(prefix="studio_v3_master_") as tmpdir:
        pre_wav = Path(tmpdir) / "pre_master.wav"
        _write_wav_stereo_16(pre_wav, mix, sr)
        cmd = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(pre_wav),
            "-af",
            f"loudnorm=I={target_lufs:g}:TP=-1.5:LRA=9",
            "-ar",
            str(sr),
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(out_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise RuntimeError(
                f"ffmpeg loudnorm failed (exit {res.returncode}): {res.stderr.strip()}"
            )

    return out_path
