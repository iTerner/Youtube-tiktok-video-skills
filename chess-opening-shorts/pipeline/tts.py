from __future__ import annotations

import argparse
import asyncio
import json
import re
import subprocess
import time
from pathlib import Path
import edge_tts
import numpy as np
import soundfile as sf
from chess_videos.v2.pipeline.script_schema import ScriptDoc

DEFAULT_VOICE = "en-US-AndrewMultilingualNeural"
DEFAULT_RATE = "+8%"
SAMPLE_RATE = 48000
EDGE_BACKOFF_SECONDS = (0.5, 1.5, 3.0, 5.0)
DEFAULT_ENGAGEMENT_QUESTION_PAUSE_S = 0.70
DEFAULT_PUZZLE_QUESTION_PAUSE_S = 1.50
DEFAULT_QUESTION_PAUSE_S = DEFAULT_PUZZLE_QUESTION_PAUSE_S
DEFAULT_REWIND_PAUSE_S = 0.65
REWIND_CUE_RE = re.compile(r"\b(rewind|reset|undo)\b", re.IGNORECASE)


def split_clauses_for_pauses(
    text: str,
    question_pause_s: float = DEFAULT_QUESTION_PAUSE_S,
    rewind_pause_s: float = 0.0,
) -> list[tuple[str, float]]:
    """Split spoken text after internal '?' sentences and short rewind cue sentences so clean pauses can be inserted."""
    clean = text.strip()
    if not clean:
        return []

    raw_sents = [
        p.strip()
        for p in re.split(r'(?<=[.!?]["\'”’)])\s+|(?<=[.!?])\s+', clean)
        if p.strip()
    ]
    if len(raw_sents) <= 1:
        return [(clean, 0.0)]

    clauses: list[tuple[str, float]] = []
    buf: list[str] = []
    used_rewind_pause = False

    for idx, sent in enumerate(raw_sents):
        buf.append(sent)
        is_last = idx == len(raw_sents) - 1
        if is_last:
            clauses.append((" ".join(buf), 0.0))
            buf = []
            continue

        ends_q = sent.rstrip("\"'”’)").endswith("?")
        pause = 0.0
        if (
            rewind_pause_s > 0.0
            and not used_rewind_pause
            and not ends_q
            and REWIND_CUE_RE.search(sent)
            and len(sent.split()) <= 8
        ):
            pause = float(rewind_pause_s)
            used_rewind_pause = True
        elif question_pause_s > 0.0 and ends_q:
            pause = float(question_pause_s)

        if pause > 0.0:
            clauses.append((" ".join(buf), pause))
            buf = []

    if buf:
        clauses.append((" ".join(buf), 0.0))
    return clauses


def split_clauses_for_question_pauses(text: str, question_pause_s: float = DEFAULT_QUESTION_PAUSE_S) -> list[tuple[str, float]]:
    """Split spoken text after internal '?' sentences so a clean thinking pause can be inserted."""
    return split_clauses_for_pauses(text, question_pause_s=question_pause_s, rewind_pause_s=0.0)


def normalize_chess_pronunciation(text: str) -> str:
    cleaned = text.replace("#", "").replace("+", "")
    cleaned = re.sub(r"\s*(?:--|—|:|;)\s*", ", ", cleaned)
    cleaned = re.sub(r",\s*,+", ", ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.strip()


def attach_source_punctuation(words: list[dict], source_text: str) -> list[dict]:
    src_tokens = source_text.split()
    out: list[dict] = []
    src_idx = 0
    for w in words:
        item = dict(w)
        wn = re.sub(r"[^a-z0-9]", "", str(item["w"]).lower())
        if wn:
            limit = min(len(src_tokens), src_idx + 4)
            for j in range(src_idx, limit):
                sn = re.sub(r"[^a-z0-9]", "", src_tokens[j].lower())
                if sn == wn:
                    canonical = src_tokens[j].strip("\"'“”‘’()[]")
                    if canonical:
                        item["w"] = canonical
                    src_idx = j + 1
                    break
        out.append(item)
    return out


def build_spoken_segments(script: ScriptDoc) -> list[dict]:
    segs: list[dict] = [
        {
            "id": "hook",
            "text": script.hook.strip(),
            "pause_after_s": 0.12,
            "hover_mate": False,
            "question_pause_s": 0.0,
        }
    ]
    for i, beat in enumerate(script.beats):
        if beat.question_pause_s is not None:
            q_pause = float(beat.question_pause_s)
        elif beat.hover_mate:
            q_pause = DEFAULT_PUZZLE_QUESTION_PAUSE_S
        else:
            q_pause = DEFAULT_ENGAGEMENT_QUESTION_PAUSE_S
        base_pause = 0.15 if not beat.hover_mate else 1.90
        ends_question = beat.say.strip().rstrip("\"'”’)").endswith("?")
        pause_after = max(base_pause, q_pause) if (ends_question and q_pause > 0.0) else base_pause
        is_rewind_beat = bool(beat.rewind_plies > 0 or beat.rewind_to_ply is not None)
        segs.append(
            {
                "id": f"beat_{i}",
                "text": beat.say.strip(),
                "pause_after_s": pause_after,
                "hover_mate": beat.hover_mate,
                "question_pause_s": q_pause,
                "rewind_pause_s": DEFAULT_REWIND_PAUSE_S if is_rewind_beat else 0.0,
            }
        )
    if script.caveat.strip():
        caveat_txt = script.caveat.strip()
        caveat_q = caveat_txt.rstrip("\"'”’)").endswith("?")
        segs.append(
            {
                "id": "caveat",
                "text": caveat_txt,
                "pause_after_s": max(0.16, DEFAULT_ENGAGEMENT_QUESTION_PAUSE_S) if caveat_q else 0.16,
                "hover_mate": False,
                "question_pause_s": DEFAULT_ENGAGEMENT_QUESTION_PAUSE_S,
            }
        )
    if script.cta.strip():
        segs.append(
            {
                "id": "cta",
                "text": script.cta.strip(),
                "pause_after_s": 0.35,
                "hover_mate": False,
                "question_pause_s": 0.0,
            }
        )
    return segs


async def _edge_synth_segment(text: str, out_mp3: Path, voice: str, rate: str) -> list[dict]:
    comm = edge_tts.Communicate(
        normalize_chess_pronunciation(text),
        voice=voice,
        rate=rate,
        boundary="WordBoundary",
        connect_timeout=15,
        receive_timeout=45,
    )
    words: list[dict] = []
    with out_mp3.open("wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                s = chunk["offset"] / 10_000_000.0
                e = (chunk["offset"] + chunk["duration"]) / 10_000_000.0
                words.append({"w": chunk["text"].strip(), "s": round(s, 3), "e": round(e, 3)})
    return words


def _mp3_to_48k_mono(mp3_path: Path, wav_path: Path) -> np.ndarray:
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(mp3_path), "-ar", str(SAMPLE_RATE), "-ac", "1", str(wav_path)],
        check=True,
    )
    data, _ = sf.read(str(wav_path), dtype="float32")
    return data


def _trim_silence(audio: np.ndarray, threshold: float = 0.008) -> tuple[np.ndarray, float]:
    idx = np.where(np.abs(audio) > threshold)[0]
    if len(idx) == 0:
        return audio, 0.0
    lead = max(0, int(idx[0]) - int(0.02 * SAMPLE_RATE))
    tail = min(len(audio), int(idx[-1]) + int(0.06 * SAMPLE_RATE))
    trimmed = audio[lead:tail].astype(np.float32, copy=True)
    fade = min(int(0.02 * SAMPLE_RATE), len(trimmed) // 2)
    if fade > 1:
        ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
        trimmed[:fade] *= ramp
        trimmed[-fade:] *= ramp[::-1]
    return trimmed, lead / SAMPLE_RATE


def tighten_internal_pauses(
    audio: np.ndarray,
    words: list[dict],
    sr: int = SAMPLE_RATE,
    max_pause_s: float = 0.28,
    target_pause_s: float = 0.14,
) -> tuple[np.ndarray, list[dict]]:
    if len(words) < 2 or len(audio) == 0 or target_pause_s >= max_pause_s:
        return audio, [dict(w) for w in words]

    fade_n = int(round(0.005 * sr))
    words_out: list[dict] = [dict(words[0])]
    chunks: list[np.ndarray] = []
    prev_end = 0
    cum_removed_s = 0.0
    n_samples = len(audio)

    for i in range(len(words) - 1):
        gap_start_s = float(words[i]["e"])
        gap_end_s = float(words[i + 1]["s"])
        gap_s = gap_end_s - gap_start_s

        if gap_s > max_pause_s:
            remove_s = gap_s - target_pause_s
            remove_samples = int(round(remove_s * sr))
            mid_idx = int(round(0.5 * (gap_start_s + gap_end_s) * sr))
            half_rem = remove_samples // 2
            min_idx = max(prev_end, int(round(gap_start_s * sr)))
            max_idx = min(n_samples, int(round(gap_end_s * sr)))
            cut_start = max(min_idx, mid_idx - half_rem)
            cut_end = min(max_idx, cut_start + remove_samples)
            if cut_end > cut_start:
                xf = min(fade_n, cut_start - prev_end, cut_end - cut_start)
                if xf > 0:
                    chunks.append(audio[prev_end : cut_start - xf])
                    alpha = np.linspace(0.0, 1.0, xf, dtype=np.float32)
                    blend = (
                        audio[cut_start - xf : cut_start] * (1.0 - alpha)
                        + audio[cut_end - xf : cut_end] * alpha
                    )
                    chunks.append(blend)
                else:
                    chunks.append(audio[prev_end:cut_start])
                prev_end = cut_end
                cum_removed_s += (cut_end - cut_start) / sr

        nxt = dict(words[i + 1])
        ws = max(0.0, float(nxt["s"]) - cum_removed_s)
        we = max(ws + 0.04, float(nxt["e"]) - cum_removed_s)
        nxt["s"] = round(ws, 3)
        nxt["e"] = round(we, 3)
        words_out.append(nxt)

    if not chunks:
        return audio, words_out

    chunks.append(audio[prev_end:])
    out_audio = np.concatenate(chunks).astype(np.float32)
    return out_audio, words_out


def _kokoro_synth_segment(text: str, wav_path: Path, pipe=None) -> np.ndarray:
    if pipe is None:
        from kokoro import KPipeline

        pipe = KPipeline(lang_code="a")
    chunks = [audio for _, _, audio in pipe(normalize_chess_pronunciation(text), voice="am_michael", speed=1.08)]
    raw = np.concatenate(chunks) if chunks else np.zeros(SAMPLE_RATE // 2, dtype=np.float32)
    tmp = wav_path.with_suffix(".24k.wav")
    sf.write(str(tmp), raw, 24000)
    return _mp3_to_48k_mono(tmp, wav_path)


def _whisper_align(wav_path: Path, model=None) -> list[dict]:
    if model is None:
        from faster_whisper import WhisperModel

        model = WhisperModel("small.en", device="cpu", compute_type="int8")
    segs, _ = model.transcribe(str(wav_path), word_timestamps=True)
    out = []
    for seg in segs:
        for w in seg.words:
            out.append({"w": w.word.strip(), "s": round(w.start, 3), "e": round(w.end, 3)})
    return out


def synthesize_narration(
    script: ScriptDoc,
    out_dir: Path,
    voice: str = DEFAULT_VOICE,
    rate: str = DEFAULT_RATE,
    max_retries: int = 4,
) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    seg_dir = out_dir / "_tts_segs"
    seg_dir.mkdir(exist_ok=True)

    segments = build_spoken_segments(script)
    all_audio: list[np.ndarray] = []
    all_words: list[dict] = []
    seg_meta: list[dict] = []
    cursor = 0.0
    locked_engine: str | None = None
    kokoro_pipe = None
    whisper_model = None

    for seg in segments:
        clauses = split_clauses_for_pauses(
            seg["text"],
            question_pause_s=float(seg.get("question_pause_s", 0.0)),
            rewind_pause_s=float(seg.get("rewind_pause_s", 0.0)),
        )
        seg_start = cursor
        seg_audio_parts: list[np.ndarray] = []
        seg_local_words: list[dict] = []
        seg_question_pauses: list[dict] = []
        clause_offset = 0.0

        for c_idx, (clause_text, clause_pause) in enumerate(clauses):
            suffix = "" if len(clauses) == 1 else f"_p{c_idx}"
            mp3_path = seg_dir / f"{seg['id']}{suffix}.mp3"
            wav_path = seg_dir / f"{seg['id']}{suffix}.wav"
            words: list[dict] = []
            audio: np.ndarray | None = None

            if locked_engine != "kokoro_fallback":
                last_err: Exception | None = None
                for attempt in range(max_retries):
                    try:
                        words = asyncio.run(_edge_synth_segment(clause_text, mp3_path, voice, rate))
                        if not (mp3_path.exists() and mp3_path.stat().st_size > 1024):
                            raise RuntimeError(f"Edge TTS produced empty or invalid mp3 for {seg['id']}{suffix}")
                        audio = _mp3_to_48k_mono(mp3_path, wav_path)
                        if locked_engine is None:
                            locked_engine = "edge_tts"
                        last_err = None
                        time.sleep(0.8)
                        break
                    except Exception as exc:
                        last_err = exc
                        if attempt < max_retries - 1:
                            delay = EDGE_BACKOFF_SECONDS[min(attempt, len(EDGE_BACKOFF_SECONDS) - 1)]
                            time.sleep(delay)

                if last_err is not None or audio is None:
                    if locked_engine == "edge_tts":
                        raise RuntimeError(
                            f"Edge TTS failed on {seg['id']}{suffix} after {max_retries} retries; "
                            "aborting to preserve single-voice consistency"
                        ) from last_err
                    locked_engine = "kokoro_fallback"

            if locked_engine == "kokoro_fallback":
                if kokoro_pipe is None:
                    from kokoro import KPipeline

                    kokoro_pipe = KPipeline(lang_code="a")
                if whisper_model is None:
                    from faster_whisper import WhisperModel

                    whisper_model = WhisperModel("small.en", device="cpu", compute_type="int8")
                audio = _kokoro_synth_segment(clause_text, wav_path, pipe=kokoro_pipe)
                words = _whisper_align(wav_path, model=whisper_model)

            trimmed_clause, lead_s = _trim_silence(audio)
            if not words:
                sf.write(str(wav_path), trimmed_clause, SAMPLE_RATE)
                if whisper_model is None:
                    from faster_whisper import WhisperModel

                    whisper_model = WhisperModel("small.en", device="cpu", compute_type="int8")
                words = _whisper_align(wav_path, model=whisper_model)
                lead_s = 0.0

            clause_words: list[dict] = []
            for w in words:
                ws = max(0.0, w["s"] - lead_s)
                we = max(ws + 0.04, w["e"] - lead_s)
                clause_words.append({"w": w["w"], "s": round(ws, 3), "e": round(we, 3)})

            clause_words = attach_source_punctuation(clause_words, clause_text)
            for w in clause_words:
                ws = w["s"] + clause_offset
                we = max(ws + 0.04, w["e"] + clause_offset)
                seg_local_words.append({"w": w["w"], "s": round(ws, 3), "e": round(we, 3)})

            seg_audio_parts.append(trimmed_clause)
            clause_dur = len(trimmed_clause) / SAMPLE_RATE
            clause_offset += clause_dur
            if clause_pause > 0.0:
                pause_t0 = seg_start + clause_offset
                pause_samples_c = int(round(clause_pause * SAMPLE_RATE))
                seg_audio_parts.append(np.zeros(pause_samples_c, dtype=np.float32))
                clause_offset += pause_samples_c / SAMPLE_RATE
                seg_question_pauses.append(
                    {"t_start": round(pause_t0, 3), "t_end": round(seg_start + clause_offset, 3)}
                )

        trimmed = (
            np.concatenate(seg_audio_parts).astype(np.float32)
            if seg_audio_parts
            else np.zeros(0, dtype=np.float32)
        )
        for w in seg_local_words:
            ws = w["s"] + seg_start
            we = max(ws + 0.04, w["e"] + seg_start)
            all_words.append({"w": w["w"], "s": round(ws, 3), "e": round(we, 3), "seg_id": seg["id"]})

        seg_dur = len(trimmed) / SAMPLE_RATE
        seg_end = seg_start + seg_dur
        if (
            float(seg.get("question_pause_s", 0.0)) > 0.0
            and seg["text"].strip().rstrip("\"'”’)").endswith("?")
        ):
            seg_question_pauses.append(
                {"t_start": round(seg_end, 3), "t_end": round(seg_end + float(seg["pause_after_s"]), 3)}
            )
        seg_entry: dict = {
            "id": seg["id"],
            "t_start": round(seg_start, 3),
            "t_end": round(seg_end, 3),
            "text": seg["text"],
        }
        if seg_question_pauses:
            seg_entry["question_pauses"] = seg_question_pauses
        seg_meta.append(seg_entry)
        all_audio.append(trimmed)
        pause_samples = int(round(seg["pause_after_s"] * SAMPLE_RATE))
        all_audio.append(np.zeros(pause_samples, dtype=np.float32))
        cursor = seg_end + (pause_samples / SAMPLE_RATE)

    full = np.concatenate(all_audio) if all_audio else np.zeros(SAMPLE_RATE, dtype=np.float32)
    voice_wav = out_dir / "voice.wav"
    sf.write(str(voice_wav), full, SAMPLE_RATE, subtype="PCM_16")

    result = {
        "duration": round(len(full) / SAMPLE_RATE, 3),
        "engine": locked_engine or "edge_tts",
        "voice": voice,
        "segments": seg_meta,
        "words": all_words,
    }
    (out_dir / "words.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--script", required=True, type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    args = parser.parse_args()
    doc = ScriptDoc(**json.loads(args.script.read_text(encoding="utf-8")))
    res = synthesize_narration(doc, args.out_dir)
    print(json.dumps({"duration": res["duration"], "engine": res["engine"], "words": len(res["words"])}))


if __name__ == "__main__":
    main()
