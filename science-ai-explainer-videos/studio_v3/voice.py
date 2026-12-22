"""Multi-provider TTS synthesis, beat-role prosody, voice mastering, and per-beat Whisper alignment."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
import subprocess
from typing import Any, Protocol, runtime_checkable
import wave

from studio_v3.config import StudioConfig

FUTURE_PROVIDERS: dict[str, str] = {
    "google_tts": (
        "Google Cloud TTS connector ('google_tts') is not yet configured. "
        "To enable it later, install `google-cloud-texttospeech` in `voice.tts_python`, "
        "set `GOOGLE_APPLICATION_CREDENTIALS` to your service-account JSON key, and "
        "register a GoogleTTSProvider implementation in `studio_v3/voice.py` before "
        "setting `voice.provider: google_tts` in `studio_config.yaml`."
    ),
    "elevenlabs": (
        "ElevenLabs connector ('elevenlabs') is not yet configured. "
        "To enable it later, install `elevenlabs` in `voice.tts_python`, "
        "set `ELEVENLABS_API_KEY` in your environment, and register an "
        "ElevenLabsTTSProvider implementation in `studio_v3/voice.py` before "
        "setting `voice.provider: elevenlabs` in `studio_config.yaml`."
    ),
    "openai_tts": (
        "OpenAI TTS connector ('openai_tts') is not yet configured. "
        "To enable it later, install `openai` in `voice.tts_python`, "
        "set `OPENAI_API_KEY` in your environment, and register an "
        "OpenAITTSProvider implementation in `studio_v3/voice.py` before "
        "setting `voice.provider: openai_tts` in `studio_config.yaml`."
    ),
}

VOICE_EQ_FILTER = (
    "highpass=f=70,"
    "equalizer=f=145:t=q:w=1.1:g=1.6,"
    "equalizer=f=2800:t=q:w=1.6:g=-0.8,"
    "equalizer=f=6800:t=q:w=1.8:g=-1.6,"
    "lowpass=f=13500,"
    "acompressor=threshold=-20dB:ratio=1.8:attack=18:release=220:makeup=1.2dB,"
    "alimiter=limit=0.95"
)


def normalize_spoken_text(text: str) -> str:
    """Smooth punctuation and hyphenated compounds to prevent Edge TTS breaks/cracks."""
    s = str(text or "").strip()
    if not s:
        return ""
    # Replace em-dashes / en-dashes / double hyphens with a smooth comma pause
    s = re.sub(r"\s*[—–]\s*|\s+--\s+", ", ", s)
    # Replace semicolons with a clean period break
    s = re.sub(r"\s*;\s*", ". ", s)
    # Replace non-numeric colons (keep times/ratios like 12:30 or 3:4 intact)
    s = re.sub(r"(?<!\d):(?!\d)", ", ", s)
    # Unwrap parentheticals into gentle comma clauses
    s = re.sub(r"\s*\(\s*", ", ", s)
    s = re.sub(r"\s*\)\s*", ", ", s)
    # Replace intra-word hyphens between ASCII letters ("thirty-eight" -> "thirty eight")
    while re.search(r"(?<=[A-Za-z])-(?=[A-Za-z])", s):
        s = re.sub(r"(?<=[A-Za-z])-(?=[A-Za-z])", " ", s)
    # Clean up duplicate/awkward punctuation and whitespace
    s = re.sub(r",\s*,+", ", ", s)
    s = re.sub(r",\s*([.!?])", r"\1", s)
    s = re.sub(r"\.\s*,", ".", s)
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"\s+([,.!?])", r"\1", s)
    return s.strip().strip(",").strip()


class ProviderNotConfiguredError(RuntimeError):
    """Raised when a planned external TTS connector is requested before configuration."""


@dataclass(frozen=True)
class BeatProsody:
    """Per-beat prosodic delivery parameters."""

    speed: float
    pitch_hz: int
    lead_in_s: float
    tail_pause_s: float

    def edge_rate_str(self) -> str:
        pct = int(round((self.speed - 1.0) * 100))
        return f"{pct:+d}%"

    def edge_pitch_str(self) -> str:
        return f"{self.pitch_hz:+d}Hz"


def prosody_for_role(
    role: str,
    base_speed: float,
    pause_after_s: float = 0.0,
) -> BeatProsody:
    """Compute role-aware prosody for a narration beat."""
    key = (role or "").strip().lower()
    pause = max(0.0, float(pause_after_s or 0.0))

    if key == "hook":
        return BeatProsody(
            speed=base_speed * 1.01,
            pitch_hz=0,
            lead_in_s=0.0,
            tail_pause_s=max(0.12, pause),
        )
    if key == "wall":
        return BeatProsody(
            speed=base_speed * 0.985,
            pitch_hz=0,
            lead_in_s=0.06,
            tail_pause_s=max(0.18, pause),
        )
    if key in ("climax", "revelation"):
        return BeatProsody(
            speed=base_speed * 0.995,
            pitch_hz=0,
            lead_in_s=0.16,
            tail_pause_s=max(0.24, pause),
        )
    if key == "payoff":
        return BeatProsody(
            speed=base_speed * 0.99,
            pitch_hz=0,
            lead_in_s=0.06,
            tail_pause_s=max(0.22, pause),
        )
    return BeatProsody(
        speed=base_speed,
        pitch_hz=0,
        lead_in_s=0.0,
        tail_pause_s=max(0.14, pause),
    )


@runtime_checkable
class TTSProvider(Protocol):
    """Protocol implemented by every TTS backend."""

    name: str
    voice_id: str

    def synthesize_beat(
        self,
        text: str,
        out_wav: Path,
        prosody: BeatProsody,
    ) -> Path:
        """Synthesize `text` to a PCM WAV file at `out_wav` and return its path."""
        ...


_EDGE_WORKER_SCRIPT = r"""
import asyncio
import json
import sys
import time
import edge_tts

payload = json.loads(sys.stdin.read())
text = payload["text"]
voice = payload["voice"]
rate = payload["rate"]
pitch = payload["pitch"]
out_mp3 = payload["out_mp3"]

async def _run():
    comm = edge_tts.Communicate(text=text, voice=voice, rate=rate, pitch=pitch)
    await comm.save(out_mp3)

last_err = None
for attempt in range(3):
    try:
        asyncio.run(_run())
        last_err = None
        break
    except Exception as exc:
        last_err = exc
        time.sleep(0.8 * (attempt + 1))

if last_err is not None:
    raise last_err
"""


_KOKORO_WORKER_SCRIPT = r"""
import json
import sys
import numpy as np
import soundfile as sf
from kokoro import KPipeline

payload = json.loads(sys.stdin.read())
text = payload["text"]
voice_spec = payload["voice"]
speed = float(payload["speed"])
lang_code = payload["lang_code"]
out_wav = payload["out_wav"]

pipeline = KPipeline(lang_code=lang_code)

if "*" in voice_spec or "+" in voice_spec:
    terms = [t.strip() for t in voice_spec.split("+") if t.strip()]
    blended = None
    total_w = 0.0
    for term in terms:
        if "*" in term:
            w_str, v_name = term.split("*", 1)
            w = float(w_str.strip())
            v_name = v_name.strip()
        else:
            w = 1.0
            v_name = term.strip()
        tensor = pipeline.load_voice(v_name)
        blended = tensor * w if blended is None else blended + tensor * w
        total_w += w
    if total_w > 0 and abs(total_w - 1.0) > 1e-6:
        blended = blended / total_w
    voice_arg = blended
else:
    voice_arg = voice_spec

chunks = []
for _gs, _ps, audio in pipeline(text, voice=voice_arg, speed=speed):
    if audio is not None and len(audio) > 0:
        chunks.append(np.asarray(audio, dtype=np.float32))

if not chunks:
    audio_out = np.zeros(2400, dtype=np.float32)
else:
    audio_out = np.concatenate(chunks)

sf.write(out_wav, audio_out, 24000, subtype="PCM_16")
"""


_WHISPER_WORKER_SCRIPT = r"""
import json
import sys
from faster_whisper import WhisperModel

payload = json.loads(sys.stdin.read())
requested_model = payload["model"]
beats = payload["beats"]

model = None
used_model = requested_model
try:
    model = WhisperModel(requested_model, device="cpu", compute_type="int8")
except Exception:
    used_model = "base.en"
    model = WhisperModel("base.en", device="cpu", compute_type="int8")

words = []
for item in beats:
    wav_path = item["wav_path"]
    beat_id = item["beat_id"]
    offset_s = float(item["offset_s"])
    segments, _info = model.transcribe(
        wav_path,
        language="en",
        word_timestamps=True,
        vad_filter=False,
    )
    for seg in segments:
        if not seg.words:
            continue
        for w in seg.words:
            token = (w.word or "").strip()
            if not token:
                continue
            words.append({
                "word": token,
                "start": round(offset_s + float(w.start), 4),
                "end": round(offset_s + float(w.end), 4),
                "beat_id": beat_id,
            })

sys.stdout.write(json.dumps({"model": used_model, "words": words}))
"""


def _run_subprocess(
    cmd: list[str],
    *,
    input_text: str | None = None,
    context: str = "subprocess",
) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        cmd,
        input=input_text,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"{context} failed (exit {proc.returncode}):\n"
            f"CMD: {' '.join(cmd)}\n"
            f"STDERR:\n{proc.stderr.strip()}"
        )
    return proc


def _convert_to_pcm_wav(src: Path, dst: Path, sample_rate: int) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    _run_subprocess(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(src),
            "-ar",
            str(sample_rate),
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            str(dst),
        ],
        context=f"ffmpeg wav conversion ({src.name})",
    )
    return dst


def probe_wav_duration(path: Path) -> float:
    """Return exact duration in seconds of a PCM WAV file (with ffprobe fallback)."""
    p = Path(path)
    try:
        with wave.open(str(p), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            if rate > 0:
                return frames / float(rate)
    except wave.Error:
        pass

    proc = _run_subprocess(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(p),
        ],
        context=f"ffprobe duration ({p.name})",
    )
    return float(proc.stdout.strip())


def _compress_internal_silences(
    samples: Any,
    sample_rate: int,
    *,
    rms_threshold: float = 150.0,
    min_gap_ms: float = 95.0,
    mid_phrase_cap_ms: float = 45.0,
    comma_cap_ms: float = 175.0,
    sentence_cap_ms: float = 250.0,
    crossfade_ms: float = 8.0,
) -> Any:
    """Tighten awkward Edge TTS mid-phrase stalls and bloated comma/sentence pauses smoothly.

    Uses an 8 ms raised-cosine crossfade at every shortened pause so joins are click-free.
    """
    import numpy as np

    if samples.size < int(sample_rate * 0.25):
        return samples

    win = max(1, int(round(sample_rate * 0.010)))  # 10 ms analysis frames
    n_wins = samples.size // win
    if n_wins < 20:
        return samples

    trimmed_view = samples[: n_wins * win].reshape(n_wins, win).astype(np.float32)
    rms = np.sqrt(np.mean(trimmed_view * trimmed_view, axis=1))
    quiet = rms < float(rms_threshold)

    min_wins = max(1, int(round(min_gap_ms / 10.0)))
    xfade = max(1, int(round(sample_rate * (crossfade_ms / 1000.0))))

    # Locate contiguous internal quiet runs (ignoring index 0 / end which are already trimmed)
    runs: list[tuple[int, int]] = []
    run_start: int | None = None
    for idx, is_q in enumerate(quiet):
        if is_q and run_start is None:
            run_start = idx
        elif not is_q and run_start is not None:
            if run_start > 0 and (idx - run_start) >= min_wins:
                runs.append((run_start * win, idx * win))
            run_start = None

    if not runs:
        return samples

    def _target_gap_samples(dur_ms: float) -> int:
        if dur_ms < 220.0:
            target_ms = min(dur_ms, mid_phrase_cap_ms)
        elif dur_ms < 360.0:
            target_ms = min(dur_ms, comma_cap_ms)
        else:
            target_ms = min(dur_ms, sentence_cap_ms)
        return max(xfade * 2, int(round(sample_rate * (target_ms / 1000.0))))

    segments: list[Any] = []
    cursor = 0
    for s_idx, e_idx in runs:
        dur_ms = (e_idx - s_idx) * 1000.0 / float(sample_rate)
        target_len = _target_gap_samples(dur_ms)
        if (e_idx - s_idx) <= target_len + xfade:
            continue
        # Keep first half of target gap on left side and second half on right side
        keep_left = target_len // 2
        keep_right = target_len - keep_left
        left_end = min(e_idx, s_idx + keep_left + xfade)
        right_start = max(s_idx, e_idx - keep_right - xfade)
        if right_start <= left_end:
            continue
        segments.append(samples[cursor:left_end].astype(np.float32))
        cursor = right_start

    if not segments:
        return samples

    segments.append(samples[cursor:].astype(np.float32))

    # Raised-cosine overlap-add crossfade across shortened silence seams
    t = np.linspace(0.0, 1.0, xfade, dtype=np.float32)
    fade_in = 0.5 * (1.0 - np.cos(np.pi * t))
    fade_out = fade_in[::-1]

    out = segments[0]
    for nxt in segments[1:]:
        ov = min(xfade, out.size, nxt.size)
        if ov < 2:
            out = np.concatenate([out, nxt])
            continue
        if ov == xfade:
            fo, fi = fade_out, fade_in
        else:
            tt = np.linspace(0.0, 1.0, ov, dtype=np.float32)
            fi = 0.5 * (1.0 - np.cos(np.pi * tt))
            fo = fi[::-1]
        blended = out[-ov:] * fo + nxt[:ov] * fi
        out = np.concatenate([out[:-ov], blended, nxt[ov:]])

    return np.clip(np.round(out), -32768, 32767).astype(np.int16)


def _pad_pcm_wav(
    src_wav: Path,
    dst_wav: Path,
    *,
    lead_in_s: float,
    tail_pause_s: float,
    sample_rate: int,
    trimmed_wav_out: Path | None = None,
    silence_threshold: int = 120,
    guard_ms: float = 25.0,
    fade_ms: float = 22.0,
) -> tuple[float, float, float]:
    """Trim dead Edge TTS silence, tighten awkward internal stalls, fade, and pad.

    Returns (actual_lead_in_s, actual_speech_s, actual_tail_s).
    """
    import numpy as np

    with wave.open(str(src_wav), "rb") as rf:
        n_channels = rf.getnchannels()
        sampwidth = rf.getsampwidth()
        rate = rf.getframerate()
        raw_frames = rf.readframes(rf.getnframes())

    if rate != sample_rate or n_channels != 1 or sampwidth != 2:
        normalized = src_wav.with_suffix(".norm.wav")
        _convert_to_pcm_wav(src_wav, normalized, sample_rate)
        with wave.open(str(normalized), "rb") as rf:
            n_channels = rf.getnchannels()
            sampwidth = rf.getsampwidth()
            rate = rf.getframerate()
            raw_frames = rf.readframes(rf.getnframes())
        normalized.unlink(missing_ok=True)

    samples = np.frombuffer(raw_frames, dtype=np.int16).copy()
    if samples.size > 0:
        active = np.flatnonzero(np.abs(samples.astype(np.int32)) > int(silence_threshold))
        if active.size > 0:
            guard = max(0, int(round(rate * (guard_ms / 1000.0))))
            start_idx = max(0, int(active[0]) - guard)
            end_idx = min(samples.size, int(active[-1]) + 1 + guard)
            samples = samples[start_idx:end_idx]

        # Tighten awkward mid-phrase hesitations & bloated comma/sentence pauses smoothly
        samples = _compress_internal_silences(samples, rate)

        # Apply smooth raised-cosine (Hann) half-window fade-in/out so consonant tails never clip
        fade_len = min(samples.size // 2, max(0, int(round(rate * (fade_ms / 1000.0)))))
        if fade_len > 0:
            t_in = np.linspace(0.0, 1.0, fade_len, dtype=np.float32)
            ramp_in = 0.5 * (1.0 - np.cos(np.pi * t_in))
            ramp_out = ramp_in[::-1]
            samples_f = samples.astype(np.float32)
            samples_f[:fade_len] *= ramp_in
            samples_f[-fade_len:] *= ramp_out
            samples = np.clip(np.round(samples_f), -32768, 32767).astype(np.int16)

    clean_frames = samples.tobytes()
    if trimmed_wav_out is not None:
        trimmed_wav_out = Path(trimmed_wav_out)
        trimmed_wav_out.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(trimmed_wav_out), "wb") as tf:
            tf.setnchannels(n_channels)
            tf.setsampwidth(sampwidth)
            tf.setframerate(rate)
            tf.writeframes(clean_frames)

    frame_bytes = n_channels * sampwidth
    speech_frames = samples.size
    lead_frames = max(0, int(round(lead_in_s * rate)))
    tail_frames = max(0, int(round(tail_pause_s * rate)))

    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(dst_wav), "wb") as wf:
        wf.setnchannels(n_channels)
        wf.setsampwidth(sampwidth)
        wf.setframerate(rate)
        if lead_frames > 0:
            wf.writeframes(b"\x00" * (lead_frames * frame_bytes))
        wf.writeframes(clean_frames)
        if tail_frames > 0:
            wf.writeframes(b"\x00" * (tail_frames * frame_bytes))

    return (
        lead_frames / float(rate),
        speech_frames / float(rate),
        tail_frames / float(rate),
    )


def _concat_pcm_wavs(wav_paths: list[Path], out_wav: Path, sample_rate: int) -> Path:
    """Concatenate mono PCM16 WAVs with a subtle warm -60 dBFS studio room-tone floor."""
    import numpy as np

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    chunks: list[np.ndarray] = []
    for path in wav_paths:
        with wave.open(str(path), "rb") as rf:
            chunks.append(np.frombuffer(rf.readframes(rf.getnframes()), dtype=np.int16))

    merged = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.int16)
    if merged.size > 0:
        # Deterministic warm-filtered studio room tone (~ -60 dBFS, peak ~24 int16)
        # prevents jarring -inf dB digital vacuum cutouts between beats.
        rng = np.random.default_rng(seed=314159)
        white = rng.standard_normal(merged.size).astype(np.float32)
        # 1-pole low-pass filter for warm mic floor without hiss
        alpha = 0.08
        warm = np.empty_like(white)
        acc = 0.0
        for i in range(white.size):
            acc = (1.0 - alpha) * acc + alpha * float(white[i])
            warm[i] = acc
        peak = float(np.max(np.abs(warm))) or 1.0
        room_tone = (warm / peak) * 24.0
        mixed = np.clip(np.round(merged.astype(np.float32) + room_tone), -32768, 32767).astype(np.int16)
    else:
        mixed = merged

    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(mixed.tobytes())
    return out_wav


def _apply_voice_mastering(src_wav: Path, dst_wav: Path, sample_rate: int) -> Path:
    """Apply studio voice EQ + compression and export 48 kHz stereo PCM WAV."""
    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    _run_subprocess(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(src_wav),
            "-af",
            VOICE_EQ_FILTER,
            "-ar",
            str(sample_rate),
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(dst_wav),
        ],
        context="ffmpeg voice mastering",
    )
    return dst_wav


class EdgeTTSProvider:
    """Microsoft Edge neural TTS via `edge-tts` in `cfg.voice.tts_python`."""

    name = "edge"

    def __init__(
        self,
        voice_id: str,
        tts_python: str,
        sample_rate: int = 48000,
    ) -> None:
        self.voice_id = voice_id
        self.tts_python = tts_python
        self.sample_rate = sample_rate

    def synthesize_beat(
        self,
        text: str,
        out_wav: Path,
        prosody: BeatProsody,
    ) -> Path:
        out_wav = Path(out_wav)
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        tmp_mp3 = out_wav.with_suffix(".edge.mp3")
        payload = {
            "text": text,
            "voice": self.voice_id,
            "rate": prosody.edge_rate_str(),
            "pitch": prosody.edge_pitch_str(),
            "out_mp3": str(tmp_mp3),
        }
        try:
            _run_subprocess(
                [self.tts_python, "-c", _EDGE_WORKER_SCRIPT],
                input_text=json.dumps(payload),
                context=f"edge-tts synthesis ({self.voice_id})",
            )
            _convert_to_pcm_wav(tmp_mp3, out_wav, self.sample_rate)
        finally:
            tmp_mp3.unlink(missing_ok=True)
        return out_wav


class KokoroTTSProvider:
    """Local Kokoro-82M neural TTS via `kokoro` in `cfg.voice.tts_python`."""

    name = "kokoro"

    def __init__(
        self,
        voice_id: str,
        tts_python: str,
        sample_rate: int = 48000,
        lang_code: str | None = None,
    ) -> None:
        self.voice_id = voice_id
        self.tts_python = tts_python
        self.sample_rate = sample_rate
        self.lang_code = lang_code or self._infer_lang_code(voice_id)

    @staticmethod
    def _infer_lang_code(voice_id: str) -> str:
        # Check primary voice token (strip blend weights like "0.6*am_michael+0.4*bm_george")
        first_token = voice_id.split("+", 1)[0].strip()
        if "*" in first_token:
            first_token = first_token.split("*", 1)[1].strip()
        if first_token.startswith(("bf_", "bm_")):
            return "b"
        return "a"

    def synthesize_beat(
        self,
        text: str,
        out_wav: Path,
        prosody: BeatProsody,
    ) -> Path:
        out_wav = Path(out_wav)
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        tmp_24k = out_wav.with_suffix(".kokoro24k.wav")
        payload = {
            "text": text,
            "voice": self.voice_id,
            "speed": prosody.speed,
            "lang_code": self.lang_code,
            "out_wav": str(tmp_24k),
        }
        try:
            _run_subprocess(
                [self.tts_python, "-c", _KOKORO_WORKER_SCRIPT],
                input_text=json.dumps(payload),
                context=f"kokoro synthesis ({self.voice_id})",
            )
            _convert_to_pcm_wav(tmp_24k, out_wav, self.sample_rate)
        finally:
            tmp_24k.unlink(missing_ok=True)
        return out_wav


def get_provider(
    name: str,
    cfg: StudioConfig,
    *,
    voice_id: str | None = None,
) -> TTSProvider:
    """Instantiate a configured TTS provider by name."""
    key = (name or "").strip().lower()
    resolved_voice = voice_id or cfg.voice.voice_id

    if key == "edge":
        return EdgeTTSProvider(
            voice_id=resolved_voice,
            tts_python=cfg.voice.tts_python,
            sample_rate=cfg.voice.sample_rate,
        )
    if key == "kokoro":
        return KokoroTTSProvider(
            voice_id=resolved_voice,
            tts_python=cfg.voice.tts_python,
            sample_rate=cfg.voice.sample_rate,
        )
    if key in FUTURE_PROVIDERS:
        raise ProviderNotConfiguredError(FUTURE_PROVIDERS[key])

    raise ValueError(
        f"Unknown TTS provider {name!r}; expected 'edge' or 'kokoro' "
        f"(future connectors: {', '.join(sorted(FUTURE_PROVIDERS))})."
    )


def _transcribe_beats_whisper(
    beat_jobs: list[dict[str, Any]],
    cfg: StudioConfig,
) -> list[dict[str, Any]]:
    """Run faster-whisper per beat in `cfg.voice.tts_python` with exact offsets."""
    if not beat_jobs:
        return []
    payload = {
        "model": cfg.voice.whisper_model,
        "beats": beat_jobs,
    }
    proc = _run_subprocess(
        [cfg.voice.tts_python, "-c", _WHISPER_WORKER_SCRIPT],
        input_text=json.dumps(payload),
        context=f"faster-whisper alignment ({cfg.voice.whisper_model})",
    )
    data = json.loads(proc.stdout)
    return list(data.get("words", []))


def _safe_slug(text: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", str(text)).strip("_")
    return cleaned or "beat"


def synthesize_script(
    script: Any,
    audio_dir: Path,
    cfg: StudioConfig,
    *,
    provider: TTSProvider | None = None,
    dynamic_prosody: bool = True,
    transcribe: bool = True,
) -> tuple[Path, Path, Path]:
    """Synthesize all beats in `script`, master to 48 kHz stereo WAV, and align words.

    Accepts any `script` object exposing `.beats`, where each beat has `.id`,
    `.role`, `.say`, `.climax`, `.pause_after_s`, and `.unit_title`.

    Returns `(narration_voice_wav, words_json, beats_json)`.
    """
    audio_dir = Path(audio_dir)
    audio_dir.mkdir(parents=True, exist_ok=True)
    beats_tmp = audio_dir / "_beats"
    beats_tmp.mkdir(parents=True, exist_ok=True)

    beats = list(getattr(script, "beats", []))
    if not beats:
        raise ValueError("Script contains no beats to synthesize.")

    prov = provider if provider is not None else get_provider(cfg.voice.provider, cfg)
    sr = cfg.voice.sample_rate

    padded_wavs: list[Path] = []
    beats_meta: list[dict[str, Any]] = []
    whisper_jobs: list[dict[str, Any]] = []

    cursor_s = 0.0
    for idx, beat in enumerate(beats):
        beat_id = str(getattr(beat, "id"))
        role = str(getattr(beat, "role", "body"))
        say = str(getattr(beat, "say", "")).strip()
        climax = bool(getattr(beat, "climax", False))
        pause_after_s = float(getattr(beat, "pause_after_s", 0.0) or 0.0)
        unit_title = str(getattr(beat, "unit_title", ""))

        if dynamic_prosody:
            prosody = prosody_for_role(role, cfg.voice.base_speed, pause_after_s)
        else:
            prosody = BeatProsody(
                speed=cfg.voice.base_speed,
                pitch_hz=0,
                lead_in_s=0.0,
                tail_pause_s=max(0.16, pause_after_s),
            )

        stem = f"{idx:03d}_{_safe_slug(beat_id)}"
        raw_wav = beats_tmp / f"{stem}_raw.wav"
        clean_wav = beats_tmp / f"{stem}_clean.wav"
        padded_wav = beats_tmp / f"{stem}_padded.wav"

        spoken_say = normalize_spoken_text(say)
        prov.synthesize_beat(spoken_say, raw_wav, prosody)
        lead_actual, speech_actual, tail_actual = _pad_pcm_wav(
            raw_wav,
            padded_wav,
            lead_in_s=prosody.lead_in_s,
            tail_pause_s=prosody.tail_pause_s,
            sample_rate=sr,
            trimmed_wav_out=clean_wav,
        )

        beat_start = cursor_s
        speech_start = cursor_s + lead_actual
        beat_end = cursor_s + lead_actual + speech_actual + tail_actual
        cursor_s = beat_end

        padded_wavs.append(padded_wav)
        beats_meta.append(
            {
                "id": beat_id,
                "unit_title": unit_title,
                "role": role,
                "climax": climax,
                "pause_after_s": pause_after_s,
                "start": round(beat_start, 4),
                "end": round(beat_end, 4),
            }
        )
        whisper_jobs.append(
            {
                "wav_path": str(clean_wav),
                "beat_id": beat_id,
                "offset_s": speech_start,
            }
        )

    concat_wav = beats_tmp / "_concat_mono.wav"
    _concat_pcm_wavs(padded_wavs, concat_wav, sr)

    narration_wav = audio_dir / "narration_voice.wav"
    _apply_voice_mastering(concat_wav, narration_wav, sr)

    words_list = _transcribe_beats_whisper(whisper_jobs, cfg) if transcribe else []

    words_json = audio_dir / "words.json"
    beats_json = audio_dir / "beats.json"
    words_json.write_text(
        json.dumps(words_list, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    beats_json.write_text(
        json.dumps(beats_meta, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    return narration_wav, words_json, beats_json
