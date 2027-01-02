import math
import struct
import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from tools.audio_energy import audio_peaks, detect_audio_silences
from tools.candidates import deduplicate_candidates, merge_candidates, rerank_prefilled_candidates
from tools.edit import export_vertical, probe_export
from tools.hook_card import render_hook_card
from tools.judge import detect_interruptions, suggest_tight_segments
from tools.scan import write_transcript_map


def _write_pcm_wav(path: Path, samples: np.ndarray, rate: int = 16000) -> Path:
    clipped = np.clip(samples, -32767, 32767).astype(np.int16)
    with wave.open(str(path), "w") as fh:
        fh.setnchannels(1)
        fh.setsampwidth(2)
        fh.setframerate(rate)
        fh.writeframes(clipped.tobytes())
    return path


def _frame_array(video: Path, tmp_path: Path, name: str, at_s: float) -> np.ndarray:
    jpg = tmp_path / name
    subprocess.check_call(
        [
            "ffmpeg", "-y", "-v", "error", "-ss", str(at_s), "-i", str(video),
            "-frames:v", "1", str(jpg),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return np.asarray(Image.open(jpg).convert("RGB"))


def test_export_vertical_rejects_unoffset_source_caption_timestamps(tmp_path):
    """Prevents Clip-2-style silent captionless exports when raw source timestamps are passed."""
    src = tmp_path / "short.mp4"
    dest = tmp_path / "out.mp4"
    subprocess.check_call(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=black:s=1280x720:d=3:r=30",
            "-f", "lavfi", "-i", "sine=f=440:d=3",
            "-shortest", str(src),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    bad_captions = [{"start": 2607.5, "end": 2610.0, "text": "STOP THAT"}]
    with pytest.raises(ValueError, match="exceeds clip duration"):
        export_vertical(src, dest, "gameplay_crop", "", bad_captions)


def test_hook_card_uses_per_line_tight_pills_not_giant_rectangle(tmp_path):
    """Shorter lines must have transparent margins outside their own tight pill."""
    out = tmp_path / "per_line.png"
    path, w, h = render_hook_card(
        "xQc started vibe coding with two PCs and is already losing it 😭",
        out,
    )
    img = Image.open(path).convert("RGBA")
    # If line 3 is noticeably narrower than the widest line, the outer bottom-left corner stays transparent
    # Check at least one line corner or check that outer margin is transparent (no giant drop-shadow box)
    assert img.getpixel((0, 0))[3] == 0
    assert img.getpixel((w - 1, h - 1))[3] == 0
    # Verify bigger font produces taller card than old 44px single-line height
    assert h >= 140


def test_global_audio_calibration_stops_post_silence_false_positives(tmp_path):
    """On a >=60s audio track, resuming normal speech after a 2s silence must NOT trigger a peak."""
    rate = 16000
    dur = 70
    t = np.arange(rate * dur, dtype=np.float32) / rate
    # Normal talking at amp=2200, with 2.5s silences every 10s, plus ONE genuine loud shout at t=45s (amp=22000)
    wave_sig = 2200.0 * np.sin(2 * math.pi * 800.0 * t)
    for pause_t in (10, 20, 30, 55):
        wave_sig[int(pause_t * rate) : int((pause_t + 2.5) * rate)] = 0.0
    wave_sig[int(45.0 * rate) : int(45.5 * rate)] = 22000.0 * np.sin(
        2 * math.pi * 800.0 * t[int(45.0 * rate) : int(45.5 * rate)]
    )
    wav = _write_pcm_wav(tmp_path / "long_speech.wav", wave_sig, rate=rate)
    peaks = audio_peaks(wav)
    assert any(abs(p["t"] - 45.0) < 0.8 for p in peaks)
    # Must NOT fire false positives right after the 10s, 20s, 30s, 55s silences
    for resume_t in (12.5, 22.5, 32.5, 57.5):
        assert not any(abs(p["t"] - resume_t) < 0.6 for p in peaks)


def test_detect_audio_silences_finds_true_dead_air(tmp_path):
    rate = 16000
    dur = 12
    t = np.arange(rate * dur, dtype=np.float32) / rate
    sig = 3000.0 * np.sin(2 * math.pi * 600.0 * t)
    sig[int(4.0 * rate) : int(7.2 * rate)] = 0.0
    wav = _write_pcm_wav(tmp_path / "sil.wav", sig, rate=rate)
    spans = detect_audio_silences(wav, min_silence_s=1.8)
    assert len(spans) == 1
    assert 3.8 <= spans[0]["start"] <= 4.3
    assert 6.9 <= spans[0]["end"] <= 7.4


def test_candidate_nms_and_editorial_rerank():
    signals = [
        {"t": 100.0, "kind": "audio"},
        {"t": 101.0, "kind": "transcript"},
        {"t": 102.0, "kind": "audio"},
        {"t": 103.0, "kind": "transcript"},
        # Nearby weaker duplicate 14s later -> should be suppressed by NMS
        {"t": 115.0, "kind": "audio"},
        {"t": 116.0, "kind": "frames"},
    ]
    merged = merge_candidates(signals, duration_s=400.0)
    assert len(merged) == 1
    assert merged[0]["score"] > 4.0  # continuous density bonus applied

    # Reranking penalizes massive dead-air windows so clean clips jump to #1
    prefilled = [
        {"peak": 100.0, "score": 5.0, "signals": ["audio", "transcript"], "speech_gap_s": 24.0, "opening_hook": {"hook_delta": 0.0}, "muted": False},
        {"peak": 300.0, "score": 4.0, "signals": ["audio", "transcript"], "speech_gap_s": 2.0, "opening_hook": {"hook_delta": 0.4}, "muted": False},
    ]
    ranked = rerank_prefilled_candidates(prefilled)
    assert ranked[0]["peak"] == 300.0
    assert ranked[0]["editorial_score"] == 4.4
    assert ranked[1]["editorial_score"] == 3.5


def test_general_purpose_silence_excision_suggest_tight_segments():
    transcript = {
        "segments": [
            {"start": 10.0, "end": 18.0, "text": "Okay watch this crazy bug right now."},
            # 3.5s dead silence from 18.0 to 21.5
            {"start": 21.5, "end": 30.0, "text": "Wait no way it actually crashed!"},
        ]
    }
    ints = detect_interruptions(transcript, 10.0, 30.0)
    assert any(item["kind"] == "dead_gap" for item in ints)
    tight = suggest_tight_segments(10.0, 30.0, ints, max_gap_s=2.5, pad_s=0.15)
    assert len(tight) == 2
    assert tight[0] == [10.0, 18.15]
    assert tight[1] == [21.35, 30.0]


def test_write_transcript_map_generates_compact_beat_summary(tmp_path):
    transcript = {
        "segments": [
            {"start": 2.0, "end": 10.0, "text": "Opening beat setup."},
            {"start": 65.0, "end": 75.0, "text": "Second minute big payoff!"},
        ]
    }
    signals = [{"t": 68.0, "kind": "audio"}, {"t": 70.0, "kind": "chat"}]
    out = write_transcript_map(tmp_path, transcript, signals, beat_s=60.0)
    body = out.read_text(encoding="utf-8")
    assert "[00:00-01:00]" in body
    assert "[01:00-01:15]" in body
    assert "[AUDIO,CHAT]" in body




def test_prefill_window_uses_audio_silence_spans_and_rerank_penalizes_choppy_windows():
    from tools.judge import prefill_window

    transcript = {
        "segments": [
            {"start": 0.0, "end": 12.0, "text": "Wait watch this crazy bug right now."},
            {"start": 12.0, "end": 30.0, "text": "Still talking cleanly with no gaps."},
        ]
    }
    silences = [{"start": 14.0, "end": 18.0, "duration": 4.0}]
    row = prefill_window(
        {"start": 0.0, "end": 30.0, "peak": 15.0, "signals": ["audio", "transcript"], "score": 4.0},
        transcript,
        silence_spans=silences,
    )
    assert len(row["tight_segments"]) == 2
    assert row["tight_segments"][0] == [0.0, 14.15]
    assert row["tight_segments"][1] == [17.85, 30.0]

    # Fragmented multi-gap window must rank below clean continuous window with same base score
    choppy = {
        "start": 0.0, "end": 75.0, "peak": 50.0, "score": 4.5,
        "signals": ["audio", "transcript"], "speech_gap_s": 5.0,
        "opening_hook": {"hook_delta": 0.0}, "muted": False,
        "tight_segments": [[0, 8], [13, 21], [26, 35], [40, 48], [53, 62], [67, 75]],
    }
    clean = {
        "start": 100.0, "end": 175.0, "peak": 130.0, "score": 4.5,
        "signals": ["audio", "transcript"], "speech_gap_s": 2.0,
        "opening_hook": {"hook_delta": 0.0}, "muted": False,
        "tight_segments": [[100.0, 175.0]],
    }
    ranked = rerank_prefilled_candidates([choppy, clean])
    assert ranked[0]["peak"] == 130.0
    assert ranked[0]["editorial_score"] > ranked[1]["editorial_score"]


def test_validate_segment_coherence_flags_franken_stitches_and_allows_micro_cuts():
    from tools.judge import validate_segment_coherence

    # xQc Clip 2 pattern: 42.2s macro-jump even though Part 2 is already 32.8s standalone!
    warns = validate_segment_coherence([(2132.0, 2145.2), (2187.4, 2220.2)])
    assert len(warns) == 1
    assert "42.2s" in warns[0]
    assert "standalone" in warns[0].lower()

    # Tight 3.0s micro-cut inside one beat -> zero warnings
    assert validate_segment_coherence([(10.0, 25.0), (28.0, 45.0)]) == []

    # Single continuous segment -> zero warnings
    assert validate_segment_coherence([(2187.4, 2220.2)]) == []

    # Gap > 25s even when neither half is >= 28s -> warning
    long_gap = validate_segment_coherence([(10.0, 20.0), (50.0, 62.0)])
    assert len(long_gap) == 1
    assert "30.0s" in long_gap[0]
