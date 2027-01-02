import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from tools.audio_energy import audio_peaks
from tools.candidates import merge_candidates, skim_gaps
from tools.chat_signals import chat_peaks
from tools.frames import frame_signals, sample_frames
from tools.review import clip_signals, marker_signals, replay_signals, write_review_pack
from tools.transcript import (
    build_initial_prompt,
    language_or_stop,
    needs_medium_retry,
    transcribe_audio,
    transcript_signals,
)


def _find_audio(work_dir: Path) -> Path | None:
    wav = work_dir / "audio.wav"
    if wav.exists():
        return wav
    m4a = work_dir / "audio.m4a"
    if m4a.exists():
        return m4a
    for match in sorted(work_dir.glob("audio.*")):
        if match.is_file() and not match.name.endswith(".scan.wav"):
            return match
    return None


def _load_json(path: Path):
    path = Path(path)
    if not path.exists() or not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _chat_events(payload) -> list[dict]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        events = payload.get("comments") or payload.get("events") or payload.get("chat") or []
        if isinstance(events, list):
            return [item for item in events if isinstance(item, dict)]
    return []


def _transcript_text(transcript: dict) -> str:
    return " ".join(str(segment.get("text") or "") for segment in (transcript.get("segments") or []))


def _fmt_mmss(seconds: float) -> str:
    total = max(0, int(round(float(seconds))))
    mins, secs = divmod(total, 60)
    hrs, mins = divmod(mins, 60)
    if hrs > 0:
        return f"{hrs:d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def write_transcript_map(
    work_dir: Path,
    transcript: dict,
    signals: list[dict],
    beat_s: float = 60.0,
) -> Path:
    """Write a compact full-video narrative beat map (WORK/transcript_map.txt) for editorial scanning."""
    work_dir = Path(work_dir)
    segments = transcript.get("segments") or []
    if not segments:
        out = work_dir / "transcript_map.txt"
        out.write_text("", encoding="utf-8")
        return out
    duration = max(float(seg.get("end") or 0.0) for seg in segments)
    lines: list[str] = []
    bucket_start = 0.0
    step = max(15.0, float(beat_s))
    while bucket_start < duration:
        bucket_end = min(duration, bucket_start + step)
        bucket_segs = [
            seg for seg in segments
            if float(seg.get("end") or 0.0) > bucket_start
            and float(seg.get("start") or 0.0) < bucket_end
        ]
        text = " ".join(str(seg.get("text") or "").strip() for seg in bucket_segs).strip()
        words = len(text.split()) if text else 0
        # Longest speech gap inside this beat
        intervals = sorted(
            (max(bucket_start, float(seg.get("start") or 0.0)), min(bucket_end, float(seg.get("end") or 0.0)))
            for seg in bucket_segs
            if str(seg.get("text") or "").strip()
        )
        max_gap = 0.0
        if len(intervals) >= 2:
            cur = intervals[0][1]
            for left, right in intervals[1:]:
                max_gap = max(max_gap, left - cur)
                cur = max(cur, right)
        elif not intervals:
            max_gap = bucket_end - bucket_start
        sig_kinds = sorted({
            str(sig.get("kind") or "").upper()
            for sig in (signals or [])
            if bucket_start <= float(sig.get("t") or -1.0) < bucket_end
            and sig.get("kind") != "frames"
        })
        badge = f" [{','.join(sig_kinds)}]" if sig_kinds else ""
        snippet = text if len(text) <= 420 else (text[:417].rstrip() + "...")
        lines.append(
            f"[{_fmt_mmss(bucket_start)}-{_fmt_mmss(bucket_end)}] "
            f"({words}w, gap={max_gap:.1f}s){badge}: {snippet}"
        )
        bucket_start = bucket_end
    out = work_dir / "transcript_map.txt"
    out.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return out


def transcribe_source(work_dir: Path) -> dict:
    """Speech of the full video. A finished transcript is used again: this is the longest step."""
    saved = work_dir / "transcript.json"
    if saved.exists():
        return _load_json(saved)
    audio = _find_audio(work_dir)
    prompt = build_initial_prompt(_load_json(work_dir / "meta.json") or {})
    options = {"vad_filter": True, "condition_on_previous_text": False, "initial_prompt": prompt}
    transcript = transcribe_audio(audio, model_size="small", beam_size=2, **options)
    if needs_medium_retry(_transcript_text(transcript)):
        transcript = transcribe_audio(audio, model_size="medium", beam_size=5, **options)
    language_or_stop(transcript)
    saved.write_text(json.dumps(transcript, indent=2), encoding="utf-8")
    return transcript


def _frame_scan(proxy: Path, dest: Path) -> tuple[int, list[dict]]:
    frames = sample_frames(proxy, dest, fps=1.0)
    return len(frames), frame_signals(frames)


def run_scan(work_dir: Path) -> Path:
    work_dir = Path(work_dir)
    audio = _find_audio(work_dir)
    proxy = work_dir / "proxy.mp4"
    signals: list[dict] = []
    duration = 0.0
    transcript: dict | None = None
    speech_signals: list[dict] = []

    # Picture and loudness do not need the speech, so they run while it is transcribed.
    pool = ThreadPoolExecutor()
    frame_job = pool.submit(_frame_scan, proxy, work_dir / "frames") if proxy.exists() else None
    peak_job = pool.submit(audio_peaks, audio) if audio is not None else None

    chat_path = work_dir / "chat.json"
    if chat_path.exists():
        signals.extend(chat_peaks(_chat_events(_load_json(chat_path))))
    signals.extend(clip_signals(work_dir / "clips.json"))
    signals.extend(replay_signals(work_dir / "replay.json"))

    meta = _load_json(work_dir / "meta.json")
    meta_dict = meta if isinstance(meta, dict) else {}

    if audio is not None:
        transcript = transcribe_source(work_dir)
        speech_signals = [*peak_job.result(), *transcript_signals(transcript)]
        if transcript.get("segments"):
            duration = max(duration, max(float(segment.get("end") or 0) for segment in transcript["segments"]))

    if frame_job is not None:
        frame_count, frame_hits = frame_job.result()
        duration = max(duration, float(frame_count))
        signals = frame_hits + signals
    pool.shutdown()
    signals.extend(speech_signals)

    if meta_dict:
        if meta_dict.get("duration"):
            duration = max(duration, float(meta_dict.get("duration") or 0.0))
        signals.extend(marker_signals(meta_dict))

    if duration:
        signals = [
            signal for signal in signals
            if 0.0 <= float(signal.get("t") or 0.0) <= duration
        ]

    if transcript is not None:
        write_transcript_map(work_dir, transcript, signals)

    duration = duration or 1.0
    candidates = skim_gaps(merge_candidates(signals, duration), duration)
    out = work_dir / "candidates.json"
    out.write_text(json.dumps(candidates, indent=2), encoding="utf-8")
    write_review_pack(work_dir, candidates, duration)
    return out
