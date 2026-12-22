"""Unit and end-to-end tests for studio_v3.music."""

from __future__ import annotations

import json
import math
from pathlib import Path
import wave

import numpy as np
import pytest

from studio_v3.config import load_config
from studio_v3.music import (
    VALID_SFX_KINDS,
    build_musical_score,
    build_sfx_bus,
    master_final_audio,
)


def _write_test_wav(path: Path, stereo: np.ndarray, sr: int = 48000) -> None:
    pcm = np.round(np.clip(stereo, -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def test_musical_score_short_and_long_timbres_and_pre_climax_duck():
    sr = 48000
    n = sr * 6
    beats = [
        {"id": "b1", "start": 0.0, "end": 2.0, "role": "hook", "climax": False, "pause_after_s": 0.0},
        {"id": "b2", "start": 2.0, "end": 4.0, "role": "wall", "climax": False, "pause_after_s": 0.5},
        {"id": "b3", "start": 4.0, "end": 6.0, "role": "climax", "climax": True, "pause_after_s": 0.0},
    ]

    short_score = build_musical_score(n, sr, beats, is_short=True)
    long_score = build_musical_score(n, sr, beats, is_short=False)

    for score in (short_score, long_score):
        assert score.shape == (n, 2)
        assert score.dtype == np.float32
        assert np.isfinite(score).all()
        peak = float(np.max(np.abs(score)))
        assert 0.1 < peak <= 1.0
        # Stereo width check (not mono copy)
        assert float(np.mean(np.abs(score[:, 0] - score[:, 1]))) > 1e-4

    # Verify 0.75 s pre-climax breath duck right before t = 4.0 s vs swell after t = 4.0 s
    pre_window = long_score[int(3.60 * sr) : int(3.98 * sr)]
    post_window = long_score[int(4.20 * sr) : int(5.00 * sr)]
    pre_rms = float(np.sqrt(np.mean(pre_window.astype(np.float64) ** 2)))
    post_rms = float(np.sqrt(np.mean(post_window.astype(np.float64) ** 2)))
    assert pre_rms < post_rms * 0.75

    # Verify Short adds low-register sub-bass pulse energy (< 110 Hz)
    fft_short = np.abs(np.fft.rfft(short_score[: sr * 2, 0].astype(np.float64)))
    fft_long = np.abs(np.fft.rfft(long_score[: sr * 2, 0].astype(np.float64)))
    freqs = np.fft.rfftfreq(sr * 2, d=1.0 / sr)
    sub_mask = (freqs >= 45.0) & (freqs <= 105.0)
    assert float(np.mean(fft_short[sub_mask])) > float(np.mean(fft_long[sub_mask]))


def test_musical_score_optional_stems(tmp_path: Path):
    sr = 48000
    n_stem = sr * 2
    t = np.arange(n_stem, dtype=np.float32) / float(sr)
    for name, freq in (("curious", 220.0), ("tension", 277.18), ("resolve", 329.63)):
        sig = 0.25 * np.sin(2.0 * math.pi * freq * t)
        _write_test_wav(tmp_path / f"{name}.wav", np.stack([sig, sig * 0.9], axis=1), sr=sr)

    beats = [
        {"id": "b1", "start": 0.0, "end": 1.5, "role": "setup", "climax": False, "pause_after_s": 0.0},
        {"id": "b2", "start": 1.5, "end": 3.0, "role": "wall", "climax": False, "pause_after_s": 0.0},
        {"id": "b3", "start": 3.0, "end": 4.5, "role": "payoff", "climax": True, "pause_after_s": 0.0},
    ]
    n = int(sr * 4.5)
    score = build_musical_score(n, sr, beats, is_short=False, stems_dir=tmp_path)
    assert score.shape == (n, 2)
    assert score.dtype == np.float32
    assert np.isfinite(score).all()
    assert float(np.max(np.abs(score))) > 0.1


def test_sfx_bus_all_seven_types_and_edge_cases():
    sr = 48000
    n = sr * 6
    cues = [
        {"time_s": 0.2, "kind": "tick", "intensity": 0.9},
        {"time_s": 0.8, "kind": "whoosh"},
        {"time_s": 1.5, "kind": "riser", "intensity": 1.1},
        {"time_s": 2.4, "kind": "thud"},
        {"time_s": 3.1, "kind": "clack"},
        {"time_s": 3.8, "kind": "data_pulse"},
        {"time_s": 4.5, "kind": "chime"},
    ]
    assert {c["kind"] for c in cues} == VALID_SFX_KINDS

    bus = build_sfx_bus(n, sr, cues)
    assert bus.shape == (n, 2)
    assert bus.dtype == np.float32
    assert np.isfinite(bus).all()
    assert float(np.max(np.abs(bus))) > 0.1

    # Verify every single SFX kind produces distinct non-silent energy individually
    for kind in sorted(VALID_SFX_KINDS):
        single = build_sfx_bus(sr * 2, sr, [{"time_s": 0.25, "kind": kind}])
        assert single.shape == (sr * 2, 2)
        assert single.dtype == np.float32
        assert np.isfinite(single).all()
        assert float(np.max(np.abs(single))) > 0.1
        # Quiet before cue onset
        assert float(np.max(np.abs(single[: int(0.20 * sr)]))) == 0.0

    # Empty cues -> clean silence
    silent = build_sfx_bus(sr, sr, [])
    assert silent.shape == (sr, 2)
    assert float(np.max(np.abs(silent))) == 0.0

    # Unknown kind -> ValueError
    with pytest.raises(ValueError, match="Unknown SFX kind"):
        build_sfx_bus(sr, sr, [{"time_s": 0.1, "kind": "laser_beam"}])


def test_master_final_audio_end_to_end(tmp_path: Path):
    cfg = load_config()
    sr = cfg.voice.sample_rate
    dur_s = 2.0
    n = int(sr * dur_s)
    t = np.arange(n, dtype=np.float32) / float(sr)

    # Synthetic 2 s voice: spoken-like harmonic tone from 0.1-1.3 s, pause from 1.3-2.0 s
    voice_env = np.where((t >= 0.1) & (t <= 1.3), 1.0, 0.0).astype(np.float32)
    voice_mono = (
        0.22 * np.sin(2.0 * math.pi * 165.0 * t)
        + 0.10 * np.sin(2.0 * math.pi * 330.0 * t)
        + 0.05 * np.sin(2.0 * math.pi * 660.0 * t)
    ) * voice_env
    voice_stereo = np.stack([voice_mono, voice_mono], axis=1)

    voice_wav = tmp_path / "narration_voice.wav"
    _write_test_wav(voice_wav, voice_stereo, sr=sr)

    beats_json = tmp_path / "beats.json"
    beats_json.write_text(
        json.dumps(
            [
                {"id": "b1", "start": 0.0, "end": 1.0, "role": "hook", "climax": False, "pause_after_s": 0.0},
                {"id": "b2", "start": 1.0, "end": 2.0, "role": "climax", "climax": True, "pause_after_s": 0.3},
            ]
        ),
        encoding="utf-8",
    )

    sfx_json = tmp_path / "sfx_cues.json"
    sfx_json.write_text(
        json.dumps(
            [
                {"time_s": 0.25, "kind": "tick"},
                {"time_s": 1.05, "kind": "chime"},
            ]
        ),
        encoding="utf-8",
    )

    dest_wav = tmp_path / "audio_master.wav"
    out = master_final_audio(
        voice_wav=voice_wav,
        beats_json=beats_json,
        sfx_cues_json=sfx_json,
        dest_wav=dest_wav,
        cfg=cfg,
        is_short=True,
    )
    assert out == dest_wav
    assert dest_wav.is_file()

    with wave.open(str(dest_wav), "rb") as wf:
        assert wf.getnchannels() == 2
        assert wf.getsampwidth() == 2
        assert wf.getframerate() == sr
        n_frames = wf.getnframes()
        assert abs((n_frames / float(sr)) - dur_s) < 0.08
        raw = wf.readframes(n_frames)

    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    assert np.isfinite(samples).all()
    assert float(np.sqrt(np.mean(samples ** 2))) > 0.02
