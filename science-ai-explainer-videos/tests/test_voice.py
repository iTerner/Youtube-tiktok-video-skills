"""Unit tests for studio_v3.voice (and lightweight checks on voice_preview)."""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
import struct
import wave

import pytest

from studio_v3.config import load_config
from studio_v3.voice import (
    BeatProsody,
    EdgeTTSProvider,
    KokoroTTSProvider,
    ProviderNotConfiguredError,
    TTSProvider,
    VOICE_EQ_FILTER,
    _compress_internal_silences,
    _concat_pcm_wavs,
    _pad_pcm_wav,
    get_provider,
    normalize_spoken_text,
    probe_wav_duration,
    prosody_for_role,
    synthesize_script,
)
from studio_v3.voice_preview import AI_MATH_PREVIEW_SCRIPT, PREVIEW_VARIANTS


@dataclass
class _DummyBeat:
    id: str
    unit_title: str
    role: str
    say: str
    climax: bool = False
    pause_after_s: float = 0.0


@dataclass
class _DummyScript:
    beats: list[_DummyBeat]


class _FakeToneProvider:
    """Fast deterministic TTSProvider emitting a 440 Hz PCM16 WAV."""

    name = "fake"
    voice_id = "fake-voice"

    def __init__(self, speech_duration_s: float = 0.4, sample_rate: int = 48000) -> None:
        self.speech_duration_s = speech_duration_s
        self.sample_rate = sample_rate
        self.calls: list[tuple[str, BeatProsody]] = []

    def synthesize_beat(self, text: str, out_wav: Path, prosody: BeatProsody) -> Path:
        self.calls.append((text, prosody))
        out_wav = Path(out_wav)
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        n_frames = int(round(self.speech_duration_s * self.sample_rate))
        amp = 6000
        samples = [
            int(amp * math.sin(2.0 * math.pi * 440.0 * i / self.sample_rate))
            for i in range(n_frames)
        ]
        with wave.open(str(out_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(self.sample_rate)
            wf.writeframes(struct.pack(f"<{n_frames}h", *samples))
        return out_wav


def test_prosody_for_role_table():
    base = 1.04

    hook = prosody_for_role("hook", base)
    assert hook == BeatProsody(speed=pytest.approx(base * 1.01), pitch_hz=0, lead_in_s=0.0, tail_pause_s=0.12)

    wall = prosody_for_role("wall", base)
    assert wall == BeatProsody(speed=pytest.approx(base * 0.985), pitch_hz=0, lead_in_s=0.06, tail_pause_s=0.18)

    climax = prosody_for_role("climax", base)
    revelation = prosody_for_role("revelation", base)
    assert climax == revelation
    assert climax == BeatProsody(speed=pytest.approx(base * 0.995), pitch_hz=0, lead_in_s=0.16, tail_pause_s=0.24)

    payoff = prosody_for_role("payoff", base)
    assert payoff == BeatProsody(speed=pytest.approx(base * 0.99), pitch_hz=0, lead_in_s=0.06, tail_pause_s=0.22)

    default = prosody_for_role("body", base)
    assert default == BeatProsody(speed=pytest.approx(base), pitch_hz=0, lead_in_s=0.0, tail_pause_s=0.14)

    # Explicit pause_after_s overrides role floor when larger
    long_pause = prosody_for_role("hook", base, pause_after_s=0.55)
    assert long_pause.tail_pause_s == pytest.approx(0.55)


def test_voice_eq_filter_and_room_tone_continuity(tmp_path: Path):
    assert "equalizer=f=145:" in VOICE_EQ_FILTER
    assert "equalizer=f=2800:" in VOICE_EQ_FILTER
    assert "equalizer=f=6800:" in VOICE_EQ_FILTER
    assert "lowpass=f=13500" in VOICE_EQ_FILTER
    assert "alimiter=limit=0.95" in VOICE_EQ_FILTER

    sr = 48000
    sil_a = tmp_path / "sil_a.wav"
    sil_b = tmp_path / "sil_b.wav"
    for p in (sil_a, sil_b):
        with wave.open(str(p), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(b"\x00\x00" * int(0.1 * sr))

    merged = tmp_path / "merged.wav"
    _concat_pcm_wavs([sil_a, sil_b], merged, sr)
    with wave.open(str(merged), "rb") as rf:
        samples = struct.unpack(f"<{rf.getnframes()}h", rf.readframes(rf.getnframes()))
    assert len(samples) == int(0.2 * sr)
    peak = max(abs(x) for x in samples)
    # Continuous subtle room tone present without clipping (> 0, <= 25 int16 ~ -62 dBFS)
    assert 1 <= peak <= 25


def test_compress_internal_silences_tightens_mid_phrase_and_comma_stalls():
    import numpy as np

    sr = 48000
    t_word = np.arange(int(0.25 * sr), dtype=np.float32) / sr
    word = (7000.0 * np.sin(2.0 * math.pi * 300.0 * t_word)).astype(np.int16)
    stall_140ms = np.zeros(int(0.14 * sr), dtype=np.int16)
    comma_450ms = np.zeros(int(0.45 * sr), dtype=np.int16)

    raw = np.concatenate([word, stall_140ms, word, comma_450ms, word])
    raw_dur = raw.size / float(sr)
    tight = _compress_internal_silences(raw, sr)
    tight_dur = tight.size / float(sr)

    # Raw = 0.75s speech + 0.14s stall + 0.45s pause = 1.34s
    # Tightened = 0.75s speech + ~0.045s + ~0.25s = ~1.045s (at least 240ms saved)
    assert raw_dur - tight_dur >= 0.24
    assert tight_dur >= 0.95


def test_normalize_spoken_text():
    raw = "Wait — thirty-eight microseconds (a super-accurate clock: 12:30); why does it drift?"
    out = normalize_spoken_text(raw)
    assert "—" not in out
    assert ";" not in out
    assert "(" not in out and ")" not in out
    assert "thirty eight" in out
    assert "super accurate" in out
    assert "12:30" in out
    assert "clock," in out


def test_pad_pcm_wav_trims_edge_silence_and_fades(tmp_path: Path):
    sr = 48000
    src = tmp_path / "with_silence.wav"
    dst = tmp_path / "padded.wav"
    clean = tmp_path / "clean.wav"
    lead_sil = [0] * int(0.25 * sr)
    tail_sil = [0] * int(0.30 * sr)
    n_tone = int(0.20 * sr)
    tone = [int(8000 * math.sin(2.0 * math.pi * 440.0 * i / sr)) for i in range(n_tone)]
    all_samples = lead_sil + tone + tail_sil
    with wave.open(str(src), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(struct.pack(f"<{len(all_samples)}h", *all_samples))

    lead_s, speech_s, tail_s = _pad_pcm_wav(
        src, dst, lead_in_s=0.05, tail_pause_s=0.10, sample_rate=sr, trimmed_wav_out=clean
    )
    assert lead_s == pytest.approx(0.05, abs=1e-3)
    assert tail_s == pytest.approx(0.10, abs=1e-3)
    # 0.20s tone + 0.015s guard * 2 = ~0.23s (far shorter than raw 0.75s)
    assert 0.20 <= speech_s <= 0.25
    assert clean.is_file()
    assert probe_wav_duration(clean) == pytest.approx(speech_s, abs=1e-3)
    # Check micro-fade starts & ends near zero (anti-click)
    with wave.open(str(clean), "rb") as rf:
        data = struct.unpack(f"<{rf.getnframes()}h", rf.readframes(rf.getnframes()))
    assert abs(data[0]) < 100
    assert abs(data[-1]) < 100


def test_beat_prosody_edge_formatting():
    p = BeatProsody(speed=1.08, pitch_hz=-2, lead_in_s=0.12, tail_pause_s=0.24)
    assert p.edge_rate_str() == "+8%"
    assert p.edge_pitch_str() == "-2Hz"

    p_flat = BeatProsody(speed=1.0, pitch_hz=0, lead_in_s=0.0, tail_pause_s=0.16)
    assert p_flat.edge_rate_str() == "+0%"
    assert p_flat.edge_pitch_str() == "+0Hz"


def test_get_provider_builtin_and_future():
    cfg = load_config()

    edge = get_provider("edge", cfg)
    assert isinstance(edge, EdgeTTSProvider)
    assert isinstance(edge, TTSProvider)
    assert edge.voice_id == cfg.voice.voice_id

    kokoro = get_provider("kokoro", cfg, voice_id="0.6*am_michael+0.4*bm_george")
    assert isinstance(kokoro, KokoroTTSProvider)
    assert isinstance(kokoro, TTSProvider)
    assert kokoro.lang_code == "a"

    kokoro_uk = get_provider("kokoro", cfg, voice_id="bm_george")
    assert isinstance(kokoro_uk, KokoroTTSProvider)
    assert kokoro_uk.lang_code == "b"

    for future_name in ("google_tts", "elevenlabs", "openai_tts"):
        with pytest.raises(ProviderNotConfiguredError) as exc_info:
            get_provider(future_name, cfg)
        msg = str(exc_info.value)
        assert future_name in msg
        assert "studio_config.yaml" in msg

    with pytest.raises(ValueError):
        get_provider("nonexistent_provider", cfg)


def test_synthesize_script_mastering_and_timing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    cfg = load_config()
    fake_provider = _FakeToneProvider(speech_duration_s=0.40, sample_rate=cfg.voice.sample_rate)

    captured_jobs: list[dict] = []

    def _fake_whisper(beat_jobs: list[dict], _cfg) -> list[dict]:
        captured_jobs.extend(beat_jobs)
        words = []
        for job in beat_jobs:
            off = float(job["offset_s"])
            words.append(
                {
                    "word": f"word_{job['beat_id']}",
                    "start": round(off + 0.05, 4),
                    "end": round(off + 0.30, 4),
                    "beat_id": job["beat_id"],
                }
            )
        return words

    monkeypatch.setattr("studio_v3.voice._transcribe_beats_whisper", _fake_whisper)

    script = _DummyScript(
        beats=[
            _DummyBeat(id="b1", unit_title="Intro", role="hook", say="First beat."),
            _DummyBeat(id="b2", unit_title="Twist", role="climax", say="Second beat.", climax=True, pause_after_s=0.40),
            _DummyBeat(id="b3", unit_title="Wrap", role="payoff", say="Third beat."),
        ]
    )

    audio_dir = tmp_path / "audio"
    wav_path, words_path, beats_path = synthesize_script(
        script,
        audio_dir,
        cfg,
        provider=fake_provider,
    )

    assert wav_path == audio_dir / "narration_voice.wav"
    assert words_path == audio_dir / "words.json"
    assert beats_path == audio_dir / "beats.json"
    assert wav_path.exists()

    # Check 48 kHz stereo PCM16 mastered output
    with wave.open(str(wav_path), "rb") as wf:
        assert wf.getframerate() == 48000
        assert wf.getnchannels() == 2
        assert wf.getsampwidth() == 2

    beats_data = json.loads(beats_path.read_text(encoding="utf-8"))
    words_data = json.loads(words_path.read_text(encoding="utf-8"))

    assert len(beats_data) == 3
    assert [b["id"] for b in beats_data] == ["b1", "b2", "b3"]
    assert beats_data[1]["climax"] is True
    assert beats_data[1]["unit_title"] == "Twist"

    # Expected durations:
    # b1 (hook): lead 0.0 + speech 0.40 + tail 0.12 = 0.52
    # b2 (climax, pause 0.40): lead 0.16 + speech 0.40 + tail 0.40 = 0.96
    # b3 (payoff): lead 0.06 + speech 0.40 + tail 0.22 = 0.68
    assert beats_data[0]["start"] == pytest.approx(0.0, abs=1e-3)
    assert beats_data[0]["end"] == pytest.approx(0.52, abs=1e-3)
    assert beats_data[1]["start"] == pytest.approx(0.52, abs=1e-3)
    assert beats_data[1]["end"] == pytest.approx(1.48, abs=1e-3)
    assert beats_data[2]["start"] == pytest.approx(1.48, abs=1e-3)
    assert beats_data[2]["end"] == pytest.approx(2.16, abs=1e-3)

    wav_dur = probe_wav_duration(wav_path)
    assert wav_dur == pytest.approx(beats_data[-1]["end"], abs=0.05)

    # Whisper offsets must equal beat_start + lead_in_s (zero drift)
    assert len(captured_jobs) == 3
    assert captured_jobs[0]["offset_s"] == pytest.approx(0.0, abs=1e-3)
    assert captured_jobs[1]["offset_s"] == pytest.approx(0.52 + 0.16, abs=1e-3)
    assert captured_jobs[2]["offset_s"] == pytest.approx(1.48 + 0.06, abs=1e-3)
    assert all(str(j["wav_path"]).endswith("_clean.wav") for j in captured_jobs)

    assert len(words_data) == 3
    assert words_data[1]["beat_id"] == "b2"
    assert words_data[1]["start"] == pytest.approx(0.68 + 0.05, abs=1e-3)


def test_synthesize_script_flat_prosody_and_empty_guard(tmp_path: Path):
    cfg = load_config()
    fake_provider = _FakeToneProvider(speech_duration_s=0.25, sample_rate=cfg.voice.sample_rate)

    with pytest.raises(ValueError):
        synthesize_script(_DummyScript(beats=[]), tmp_path / "empty", cfg, provider=fake_provider)

    script = _DummyScript(
        beats=[
            _DummyBeat(id="b1", unit_title="Climax", role="climax", say="Flat delivery.", climax=True),
        ]
    )
    synthesize_script(
        script,
        tmp_path / "flat",
        cfg,
        provider=fake_provider,
        dynamic_prosody=False,
        transcribe=False,
    )
    _, prosody = fake_provider.calls[0]
    assert prosody.speed == pytest.approx(cfg.voice.base_speed)
    assert prosody.pitch_hz == 0
    assert prosody.lead_in_s == 0.0


def test_voice_preview_spec_integrity():
    roles = [b.role for b in AI_MATH_PREVIEW_SCRIPT.beats]
    assert roles == ["hook", "wall", "climax", "payoff"]
    filenames = [v.filename for v in PREVIEW_VARIANTS]
    assert filenames == [
        "01_edge_andrew_dynamic.mp3",
        "02_edge_andrew_flat.mp3",
        "03_edge_brian_dynamic.mp3",
        "04_edge_steffan_dynamic.mp3",
        "05_edge_ryan_uk_dynamic.mp3",
        "06_kokoro_transatlantic_115x.mp3",
    ]
