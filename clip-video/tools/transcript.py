import inspect
import os
import re
from pathlib import Path

from tools.validate import ClipStop

_MODEL_CACHE: dict[tuple, object] = {}

_SLANG_VOCAB = (
    "Chat, Twitch, low-key though, slop, zerg, PC, Claude Code, Codex, "
    "Fortnite, bro, literally, vibe coding, clip that, cooked"
)

_AI_CODING_HINT_RE = re.compile(
    r"\b(?:ai|claude|codex|gpt|llm|coding|agent|agents|battle royale|game dev|vibe coding|pc|swarm|zerg)\b",
    re.IGNORECASE,
)

_CUES = (
    "no way",
    "clip that",
    "did you see",
    "oh my god",
    "let me tell you",
    "this one time",
    "wait what",
    "wait no",
    "are you kidding",
    "what are you doing",
    "what the",
    "holy shit",
    "holy crap",
    "bro what",
    "why did it",
    "no no no",
    "stop stop",
    "turn it off",
    "what is happening",
)


def build_initial_prompt(meta: dict | None = None) -> str:
    """Build a compact Whisper initial_prompt seeded with streamer/title + Twitch/AI slang."""
    meta = meta or {}
    parts: list[str] = []
    streamer = str(meta.get("channel") or meta.get("uploader") or "").strip()
    title = str(meta.get("title") or "").strip()
    if streamer:
        parts.append(streamer)
    if title:
        # Keep prompt concise so Whisper doesn't hallucinate title words into silence
        clean_title = re.sub(r"\s+", " ", title)[:120].strip()
        if clean_title:
            parts.append(clean_title)
    parts.append(_SLANG_VOCAB)
    return ". ".join(parts)


def normalize_transcript_text(text: str, context: str = "") -> str:
    """Conservative post-normalization for unambiguous Twitch/gaming/AI ASR slips."""
    out = str(text or "")
    if not out:
        return out
    # "low keto" / "low-keto" -> "low-key though" (unambiguous fast-speech ASR slip)
    out = re.sub(r"\blow[\s-]+keto\b", "low-key though", out, flags=re.IGNORECASE)
    out = re.sub(r"\blow\s+key\b", "low-key", out, flags=re.IGNORECASE)
    out = re.sub(r"\blowkey\b", "low-key", out, flags=re.IGNORECASE)
    combined_ctx = f"{context} {out}"
    if _AI_CODING_HINT_RE.search(combined_ctx):
        out = re.sub(r"\b(?:cloud|clod)\s+code\b", "Claude Code", out, flags=re.IGNORECASE)
    return out


def _normalize_words(words: list[dict], ai_context: bool) -> list[dict]:
    if not words:
        return []
    out: list[dict] = []
    i = 0
    n = len(words)
    while i < n:
        cur = dict(words[i])
        w0 = str(cur.get("word") or "").strip()
        w0_clean = re.sub(r"[^a-z0-9']+", "", w0.lower())
        if i + 1 < n:
            nxt = words[i + 1]
            w1 = str(nxt.get("word") or "").strip()
            w1_clean = re.sub(r"[^a-z0-9']+", "", w1.lower())
            punct = re.search(r"[.,!?]+$", w1)
            trail = punct.group(0) if punct else ""
            if w0_clean == "low" and w1_clean == "keto":
                out.append({
                    "start": float(cur.get("start") or 0.0),
                    "end": float(cur.get("end") or cur.get("start") or 0.0),
                    "word": "low-key",
                })
                out.append({
                    "start": float(nxt.get("start") or 0.0),
                    "end": float(nxt.get("end") or nxt.get("start") or 0.0),
                    "word": "though" + trail,
                })
                i += 2
                continue
            if w0_clean == "low" and w1_clean == "key":
                out.append({
                    "start": float(cur.get("start") or 0.0),
                    "end": float(nxt.get("end") or cur.get("end") or 0.0),
                    "word": "low-key" + trail,
                })
                i += 2
                continue
            if ai_context and w0_clean in {"cloud", "clod"} and w1_clean == "code":
                out.append({
                    "start": float(cur.get("start") or 0.0),
                    "end": float(cur.get("end") or cur.get("start") or 0.0),
                    "word": "Claude",
                })
                out.append({
                    "start": float(nxt.get("start") or 0.0),
                    "end": float(nxt.get("end") or nxt.get("start") or 0.0),
                    "word": "Code" + trail,
                })
                i += 2
                continue
        if w0_clean == "lowkey":
            punct = re.search(r"[.,!?]+$", w0)
            cur["word"] = "low-key" + (punct.group(0) if punct else "")
        out.append(cur)
        i += 1
    return out


def normalize_transcript(transcript: dict, context: str = "") -> dict:
    """Apply conservative ASR slip normalization across a transcript's segments and word timestamps."""
    if not isinstance(transcript, dict):
        return transcript
    all_text = " ".join(str(seg.get("text") or "") for seg in (transcript.get("segments") or []))
    ai_ctx = bool(_AI_CODING_HINT_RE.search(f"{context} {all_text}"))
    seg_ctx = f"{context} ai".strip() if ai_ctx else ""
    packed = []
    for seg in transcript.get("segments") or []:
        new_seg = dict(seg)
        new_seg["text"] = normalize_transcript_text(seg.get("text") or "", context=seg_ctx)
        if seg.get("words"):
            new_seg["words"] = _normalize_words(seg["words"], ai_context=ai_ctx)
        packed.append(new_seg)
    return {"language": transcript.get("language"), "segments": packed}


def cuda_available() -> bool:
    try:
        import ctranslate2

        if int(ctranslate2.get_cuda_device_count() or 0) > 0:
            return True
    except Exception:
        pass
    try:
        import torch

        return bool(torch.cuda.is_available())
    except Exception:
        return False


def whisper_runtime() -> tuple[str, str]:
    # Not "mps": the Apple graphics mode of ctranslate2 4.9 is experimental. It is two times
    # faster, but it lost the punchline of a test clip that the processor heard.
    if cuda_available():
        return "cuda", "float16"
    return "cpu", "int8"


def _default_cpu_threads() -> int:
    return min(8, os.cpu_count() or 4)


def _instantiate_model(model_cls, model_size: str, device: str, compute_type: str, threads: int):
    try:
        params = inspect.signature(model_cls.__init__).parameters
    except Exception:
        params = {}
    has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    if "cpu_threads" in params or has_var_kw:
        return model_cls(model_size, device=device, compute_type=compute_type, cpu_threads=threads)
    return model_cls(model_size, device=device, compute_type=compute_type)


def _load_whisper_model(model_size: str, cpu_threads: int | None = None):
    from faster_whisper import WhisperModel

    device, compute_type = whisper_runtime()
    threads = int(cpu_threads) if cpu_threads is not None else _default_cpu_threads()
    cache_key = (WhisperModel, str(model_size), device, compute_type, threads)
    if cache_key in _MODEL_CACHE:
        return _MODEL_CACHE[cache_key]
    try:
        model = _instantiate_model(WhisperModel, model_size, device, compute_type, threads)
    except Exception:
        if device == "cpu":
            raise
        fallback_key = (WhisperModel, str(model_size), "cpu", "int8", threads)
        if fallback_key in _MODEL_CACHE:
            return _MODEL_CACHE[fallback_key]
        model = _instantiate_model(WhisperModel, model_size, "cpu", "int8", threads)
        _MODEL_CACHE[fallback_key] = model
        return model
    _MODEL_CACHE[cache_key] = model
    return model


def _is_invented(segment) -> bool:
    """True for text that Whisper made up in silence, music or game sound."""
    # "You", "Bye.": unlikely speech with low confidence.
    if getattr(segment, "no_speech_prob", 0.0) > 0.6 and getattr(segment, "avg_logprob", 0.0) < -0.7:
        return True
    # Whole sentences that nobody said get no time of their own: many words at one moment.
    words = getattr(segment, "words", None) or []
    instant = sum(float(word.end) - float(word.start) < 0.03 for word in words)
    return len(words) >= 4 and instant / len(words) > 0.3


def transcribe_audio(
    audio_path: Path,
    model_size: str = "small",
    *,
    language: str | None = None,
    beam_size: int | None = None,
    vad_filter: bool | None = None,
    condition_on_previous_text: bool | None = None,
    initial_prompt: str | None = None,
    cpu_threads: int | None = None,
) -> dict:
    model = _load_whisper_model(model_size, cpu_threads=cpu_threads)
    extra_kwargs: dict = {}
    if language is not None:
        extra_kwargs["language"] = language
    if beam_size is not None:
        extra_kwargs["beam_size"] = int(beam_size)
    if vad_filter is not None:
        extra_kwargs["vad_filter"] = bool(vad_filter)
    if condition_on_previous_text is not None:
        extra_kwargs["condition_on_previous_text"] = bool(condition_on_previous_text)
    if initial_prompt:
        extra_kwargs["initial_prompt"] = str(initial_prompt)

    try:
        params = inspect.signature(model.transcribe).parameters
        has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
        filtered = (
            extra_kwargs
            if has_var_kw
            else {k: v for k, v in extra_kwargs.items() if k in params}
        )
    except Exception:
        filtered = extra_kwargs

    segments, info = model.transcribe(str(audio_path), word_timestamps=True, **filtered)
    packed = []
    for segment in segments:
        if _is_invented(segment):
            continue
        words = []
        for word in getattr(segment, "words", None) or []:
            words.append({
                "start": float(word.start),
                "end": float(word.end),
                "word": str(word.word).strip(),
            })
        packed.append({
            "start": segment.start,
            "end": segment.end,
            "text": segment.text,
            "words": words,
        })
    raw = {"language": info.language, "segments": packed}
    return normalize_transcript(raw, context=str(initial_prompt or ""))


def language_or_stop(transcript: dict) -> dict:
    language = str(transcript.get("language") or "").lower()
    if language not in {"en", "english"}:
        raise ClipStop("Speech is not English.")
    return transcript


def transcript_signals(transcript: dict) -> list[dict]:
    hits = []
    for segment in transcript.get("segments") or []:
        text = str(segment.get("text") or "").lower()
        if any(cue in text for cue in _CUES):
            hits.append({"t": float(segment.get("start") or 0.0), "kind": "transcript"})
    return hits


def needs_medium_retry(text: str) -> bool:
    letters = sum(1 for ch in str(text or "").strip() if ch.isalpha())
    return letters < 3


def fill_gaps(base: dict, other: dict, min_gap_s: float = 1.2) -> dict:
    """``base`` plus the speech of ``other`` in every stretch where ``base`` has no words.

    Over game sound one pass often misses a spoken line that another pass hears.
    """
    base_words = [word for segment in base["segments"] for word in segment["words"]]
    edges = [0.0, *(edge for word in base_words for edge in (word["start"], word["end"])), float("inf")]
    gaps = [(a, b) for a, b in zip(edges[::2], edges[1::2]) if b - a >= min_gap_s]
    filled = list(base["segments"])
    for segment in other["segments"]:
        for start, end in gaps:
            words = [w for w in segment["words"] if start <= w["start"] and w["end"] <= end + 0.1]
            if words:
                filled.append({
                    "start": words[0]["start"],
                    "end": words[-1]["end"],
                    "text": " ".join(w["word"] for w in words),
                    "words": words,
                })
    return {**base, "segments": sorted(filled, key=lambda segment: segment["start"])}
