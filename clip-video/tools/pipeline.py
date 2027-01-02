import inspect
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from tools.audio_energy import audio_peaks, detect_audio_silences
from tools.candidates import rerank_prefilled_candidates
from tools.captions import (
    caption_lines_for_segments,
    caption_lines_for_window,
    remap_captions_for_segments,
)
from tools.copycheck import copy_errors, validate_viral_copy
from tools.cover import write_cover
from tools.cut import cut_segments_with_fallback, cut_window_with_fallback, parse_segments
from tools.edit import _video_duration, export_clean_frame, export_vertical, resolve_layout
from tools.framing import audit_clip, build_plan
from tools.judge import prefill_window, validate_segment_coherence
from tools.layout import (
    chat_box_readable,
    choose_layout,
    detect_facecam,
)
from tools.package import cleanup_work, publish_analysis, write_clip_txt, write_zero_clip_run
from tools.run import prepare_run
from tools.scan import run_scan
from tools.transcript import build_initial_prompt, fill_gaps, needs_medium_retry, transcribe_audio


def _load_json(path: Path):
    path = Path(path)
    if not path.exists() or not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _source_type(meta: dict | None) -> str:
    meta = meta or {}
    blob = " ".join(
        [str(meta.get("title") or ""), str(meta.get("category") or "")]
        + [str(item) for item in (meta.get("categories") or [])]
        + [str(item) for item in (meta.get("tags") or [])]
    ).lower()
    if "just chatting" in blob or "just_chatting" in blob:
        return "just_chatting"
    if re.search(r"\birl\b", blob) or "in real life" in blob:
        return "irl"
    if any(token in blob for token in ("game", "gaming", "gta", "fortnite", "minecraft", "valorant")):
        return "gaming"
    return "edited"


def _format_source_credit(url: str, meta: dict | None) -> str:
    meta = meta or {}
    lower = str(url or "").lower()
    if "youtube.com" in lower or "youtu.be" in lower:
        uploader_id = str(meta.get("uploader_id") or "").strip()
        if uploader_id.startswith("@"):
            return f"YOUTUBE.COM/{uploader_id}".upper()
        fallback = str(meta.get("channel") or meta.get("uploader") or uploader_id).strip()
        if not fallback:
            return ""
        handle = f"@{fallback.lstrip('@').replace(' ', '')}"
        return f"YOUTUBE.COM/{handle}".upper()
    raw_handle = str(
        meta.get("uploader_id") or meta.get("channel") or meta.get("uploader") or ""
    ).strip()
    if not raw_handle:
        return ""
    if "twitch.tv" in lower:
        return f"TWITCH.TV/{raw_handle.lstrip('@')}".upper()
    if "kick.com" in lower:
        return f"KICK.COM/{raw_handle.lstrip('@')}".upper()
    return ""


def _extract_jpeg(src: Path, dest: Path, timestamp: float) -> Path:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.check_call(
        [
            "ffmpeg", "-y", "-ss", str(max(0.0, timestamp)), "-i", str(src),
            "-frames:v", "1", str(dest),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return dest


def _clip_local_captions(caption_lines: list[dict], window_start: float) -> list[dict]:
    local = []
    for line in caption_lines:
        item = {
            "start": round(max(0.0, float(line.get("start") or 0.0) - window_start), 3),
            "end": round(max(0.0, float(line.get("end") or 0.0) - window_start), 3),
            "text": str(line.get("text") or ""),
        }
        if line.get("scream"):
            item["scream"] = True
        if line.get("intensity") is not None:
            item["intensity"] = line["intensity"]
        words = []
        for word in line.get("words") or []:
            w_item = {
                "start": round(max(0.0, float(word.get("start") or 0.0) - window_start), 3),
                "end": round(max(0.0, float(word.get("end") or 0.0) - window_start), 3),
                "word": str(word.get("word") or ""),
            }
            if word.get("scream"):
                w_item["scream"] = True
            if word.get("intensity") is not None:
                w_item["intensity"] = word["intensity"]
            words.append(w_item)
        if words:
            item["words"] = words
        local.append(item)
    return local


def _resolve_captions(work_dir: Path, start: float, end: float, caption_lines, transcript=None) -> list[dict]:
    lines = list(caption_lines or [])
    if lines:
        return lines
    if not isinstance(transcript, dict):
        transcript = _load_json(work_dir / "transcript.json")
    if isinstance(transcript, dict):
        return caption_lines_for_window(transcript, start, end)
    return []


def _overlapping_segment_text(transcript: dict, start: float, end: float) -> str:
    parts = []
    for segment in transcript.get("segments") or []:
        seg_start = float(segment.get("start") or 0.0)
        seg_end = float(segment.get("end") or seg_start)
        if seg_end <= start or seg_start >= end:
            continue
        parts.append(str(segment.get("text") or ""))
    return " ".join(parts)


def _extract_window_audio(window: Path, dest: Path) -> Path:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.check_call(
        [
            "ffmpeg", "-y", "-i", str(window),
            "-vn", "-ac", "1", "-ar", "16000", str(dest),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return dest


def _offset_transcript(transcript: dict, offset: float) -> dict:
    packed = []
    for segment in transcript.get("segments") or []:
        words = []
        for word in segment.get("words") or []:
            word_start = float(word.get("start") or 0.0) + offset
            word_end = float(word.get("end") or word.get("start") or 0.0) + offset
            words.append({
                "start": word_start,
                "end": word_end,
                "word": str(word.get("word") or "").strip(),
            })
        packed.append({
            "start": float(segment.get("start") or 0.0) + offset,
            "end": float(segment.get("end") or 0.0) + offset,
            "text": str(segment.get("text") or ""),
            "words": words,
        })
    return {"language": transcript.get("language"), "segments": packed}


def _call_transcribe(audio_path: Path, **kwargs):
    try:
        params = inspect.signature(transcribe_audio).parameters
        has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
        filtered = kwargs if has_var_kw else {k: v for k, v in kwargs.items() if k in params}
    except Exception:
        filtered = kwargs
    return transcribe_audio(audio_path, **filtered)


def _pass2_window_transcript(
    work_dir: Path,
    window: Path,
    index: int,
    meta_dict: dict | None = None,
) -> dict | None:
    """Pass 2 high-accuracy STT: always re-transcribe kept clip audio with medium.en."""
    audio_path = work_dir / f"window_{index:02d}.wav"
    try:
        _extract_window_audio(window, audio_path)
        # No silence filter: it removes speech that has game sound under it. The prompt
        # gives correct names but hides some lines, so a pass without it fills the gaps.
        passes = [
            _call_transcribe(
                audio_path,
                model_size="medium.en",
                language="en",
                beam_size=5,
                vad_filter=False,
                condition_on_previous_text=False,
                initial_prompt=prompt,
            )
            for prompt in (build_initial_prompt(meta_dict), None)
        ]
        result = fill_gaps(*passes)
        if result["segments"]:
            return result
    except Exception as exc:
        print(
            f"pass-2 STT warning: speech recognition failed ({exc}); falling back to Pass-1 transcript.",
            file=sys.stderr,
        )
    return None


def _medium_window_transcript(work_dir: Path, window: Path, index: int, start: float, end: float):
    transcript = _load_json(work_dir / "transcript.json")
    if not isinstance(transcript, dict):
        return None
    if not needs_medium_retry(_overlapping_segment_text(transcript, start, end)):
        return None
    audio_path = work_dir / f"window_{index:02d}.wav"
    _extract_window_audio(window, audio_path)
    medium = _call_transcribe(
        audio_path,
        model_size="medium.en",
        language="en",
        beam_size=5,
        vad_filter=True,
        condition_on_previous_text=False,
    )
    if not isinstance(medium, dict):
        return None
    return _offset_transcript(medium, start)


def _source_link(url: str, start: float) -> str:
    """Link to the moment in the source."""
    if "youtube.com" in url or "youtu.be" in url:
        return f"{url}{'&' if '?' in url else '?'}t={int(start)}s"
    return f"{url} at {int(start)}s"


def _find_work_audio(work_dir: Path) -> Path | None:
    for name in ("audio.wav", "audio.m4a"):
        candidate = work_dir / name
        if candidate.exists() and candidate.is_file():
            return candidate
    for match in sorted(work_dir.glob("audio.*")):
        if match.is_file() and not match.name.endswith(".scan.wav"):
            return match
    return None


def _write_prefill(work_dir: Path) -> None:
    candidates = _load_json(work_dir / "candidates.json")
    if not isinstance(candidates, list):
        return
    transcript = _load_json(work_dir / "transcript.json")
    if not isinstance(transcript, dict):
        transcript = {}
    all_silences: list[dict] = []
    all_peaks: list[dict] = []
    audio_path = _find_work_audio(work_dir)
    if audio_path is not None:
        try:
            all_silences = detect_audio_silences(audio_path, min_silence_s=2.0)
        except Exception:
            all_silences = []
        try:
            all_peaks = audio_peaks(audio_path)
        except Exception:
            all_peaks = []
    prefilled = []
    for candidate in candidates:
        c_start = float(candidate.get("start") or 0.0)
        c_end = float(candidate.get("end") or 0.0)
        win_silences = [
            sp for sp in all_silences
            if float(sp.get("end") or 0.0) > c_start and float(sp.get("start") or 0.0) < c_end
        ]
        win_peaks = [
            pk for pk in all_peaks
            if c_start <= float(pk.get("t") or -1.0) <= c_end
        ]
        prefilled.append(
            prefill_window(
                candidate,
                transcript,
                silence_spans=win_silences,
                audio_peaks_list=win_peaks,
            )
        )
    ranked = rerank_prefilled_candidates(prefilled)
    (work_dir / "prefill.json").write_text(json.dumps(ranked, indent=2), encoding="utf-8")
    # Sync review.json watch order with editorial_score when review.json exists
    review_path = work_dir / "review.json"
    review_payload = _load_json(review_path)
    if isinstance(review_payload, dict) and isinstance(review_payload.get("candidates"), list):
        by_peak = {
            round(float(item.get("peak") or 0.0), 3): item
            for item in review_payload["candidates"]
        }
        reordered = []
        for row in ranked:
            key = round(float(row.get("peak") or 0.0), 3)
            rev = by_peak.pop(key, None)
            if rev is not None:
                rev = dict(rev)
                rev["editorial_score"] = row.get("editorial_score", rev.get("score"))
                reordered.append(rev)
        reordered.extend(by_peak.values())
        review_path.write_text(json.dumps({"candidates": reordered}, indent=2), encoding="utf-8")


def start_run(url: str, override: str | None = None) -> dict:
    result = prepare_run(url, override=override)
    work_dir = Path(result["work_dir"])
    if not result.get("zero"):
        run_scan(work_dir)
        _write_prefill(work_dir)
    return result


def _choose_framing(window: Path, layout: str, src_type: str):
    plan = None
    if not layout:
        layout = choose_layout(src_type, has_facecam=True)
        if layout == "gameplay_stack":
            plan = build_plan(window)
            layout = choose_layout(src_type, plan.is_split)
    return resolve_layout(window, layout, plan)


def finish_keep(
    work_dir,
    output_dir,
    url,
    index,
    start,
    end,
    layout,
    title,
    copy_fields,
    cover_words,
    caption_lines,
    segments=None,
    hook_title: str = "",
    hook_duration: float = 5.0,
    hook_style: str = "absurd",
    red_phrases: list[str] | None = None,
) -> dict:
    work_dir = Path(work_dir)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    index = int(index)
    parsed_segments = parse_segments(segments) if segments else []
    if parsed_segments:
        start = parsed_segments[0][0]
        end = parsed_segments[-1][1]
    else:
        if start is None or end is None:
            raise ValueError("Provide --start and --end, or --segments.")
        start = float(start)
        end = float(end)
    if errors := copy_errors(copy_fields, cover_words=cover_words, title=title, hook_title=hook_title):
        raise ValueError(" ".join(errors))
    copy_warnings = validate_viral_copy(copy_fields, hook_title=hook_title)
    coherence_warnings = validate_segment_coherence(parsed_segments)

    window = work_dir / f"window_{index:02d}.mp4"
    is_multi = len(parsed_segments) > 1
    if is_multi:
        cut_segments_with_fallback(url, parsed_segments, window, work_dir)
        total_dur = sum(seg_end - seg_start for seg_start, seg_end in parsed_segments)
    else:
        cut_window_with_fallback(url, start, end, window, work_dir)
        total_dur = max(0.0, end - start)

    actual_dur = _video_duration(window)
    effective_dur = actual_dur if actual_dur > 0.0 else total_dur
    mid = max(0.0, min(total_dur / 2.0, max(0.0, effective_dur - 0.1)))
    detect_frame = work_dir / f"detect_{index:02d}.jpg"
    _extract_jpeg(window, detect_frame, mid)
    meta = _load_json(work_dir / "meta.json")
    meta_dict = meta if isinstance(meta, dict) else {}
    src_type = _source_type(meta_dict)
    with ThreadPoolExecutor() as pool:
        speech_job = None if caption_lines else pool.submit(_pass2_window_transcript, work_dir, window, index, meta_dict)
        layout, plan = _choose_framing(window, layout, src_type)
        facecam = detect_facecam(detect_frame)
        keep_chat = chat_box_readable(detect_frame)

    if caption_lines:
        if is_multi:
            lines = remap_captions_for_segments(list(caption_lines), parsed_segments)
        else:
            lines = _clip_local_captions(list(caption_lines), start)
    else:
        pass2_transcript = speech_job.result()
        if isinstance(pass2_transcript, dict) and (pass2_transcript.get("segments") or []):
            lines = caption_lines_for_window(pass2_transcript, 0.0, max(total_dur, effective_dur))
        elif is_multi:
            transcript = _load_json(work_dir / "transcript.json")
            lines = (
                caption_lines_for_segments(transcript, parsed_segments)
                if isinstance(transcript, dict)
                else []
            )
        else:
            lines = _clip_local_captions(
                _resolve_captions(work_dir, start, end, None, transcript=None),
                start,
            )

    clip_path = output_dir / f"clip_{index:02d}.mp4"
    source_credit = _format_source_credit(url, meta_dict)
    export_kwargs = {
        "facecam": facecam,
        "keep_chat": keep_chat,
        "source_credit": source_credit,
        "plan": plan,
    }
    if str(hook_title or "").strip():
        export_kwargs["hook_title"] = str(hook_title).strip()
        export_kwargs["hook_duration"] = float(hook_duration or 5.0)
        if str(hook_style or "absurd").lower() != "absurd":
            export_kwargs["hook_style"] = str(hook_style).lower()
    cleaned_red = [str(p or "").strip() for p in (red_phrases or []) if str(p or "").strip()]
    if cleaned_red:
        export_kwargs["red_phrases"] = cleaned_red[:3]
    export_vertical(
        window,
        clip_path,
        layout,
        title,
        lines,
        **export_kwargs,
    )

    cover_frame = work_dir / f"cover_frame_{index:02d}.jpg"
    export_clean_frame(window, cover_frame, layout, mid, facecam=facecam, keep_chat=keep_chat, plan=plan)
    cover_path = output_dir / f"clip_{index:02d}.jpg"
    write_cover(cover_frame, cover_path, cover_words)

    txt_path = output_dir / f"clip_{index:02d}.txt"
    write_clip_txt(txt_path, copy_fields, source=_source_link(url, start))

    framing_warnings = audit_clip(clip_path, plan) if plan else []
    return {
        "clip": clip_path,
        "cover": cover_path,
        "txt": txt_path,
        "layout": layout,
        "copy_warnings": copy_warnings,
        "coherence_warnings": coherence_warnings,
        "framing_warnings": framing_warnings,
    }


def finish_run(work_dir, output_dir, kept_count: int, reason: str | None = None) -> Path:
    work_dir = Path(work_dir)
    output_dir = Path(output_dir)
    if kept_count == 0:
        write_zero_clip_run(output_dir, reason or "No clips kept.")
    publish_analysis(work_dir, output_dir)
    cleanup_work(work_dir)
    return output_dir
