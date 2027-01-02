import re
from pathlib import Path

from tools import fonts

_MASKS = (
    (re.compile(r"\bfucking\b", re.I), "F*CKING"),
    (re.compile(r"\bfuck\b", re.I), "F*CK"),
    (re.compile(r"\bshit\b", re.I), "SH*T"),
    (re.compile(r"\bbitch\b", re.I), "B*TCH"),
)

MAX_WORDS = 3
MAX_CHARS = 18
GAP_SPLIT = 0.45
LEAD_IN = 0.05
HOLD = 0.14
CREAM = "&H00E4EFF4"
AMBER = "&H0029B4F0"
SCREAM_RED = "&H002020E8"
SCREAM_WHITE = "&H00FFFFFF"
INK = "&H00080808"
CAPTION_FONT = fonts.IMPACT
CAPTION_SIZE = 88
HIGHLIGHT_PAD_X = 16
HIGHLIGHT_PAD_TOP = 14
HIGHLIGHT_PAD_BOT = 18
STACK_CAPTION_Y = 722
FILL_CAPTION_Y = 1280


def mask_caption_swears(text: str) -> str:
    masked = text
    for pattern, repl in _MASKS:
        masked = pattern.sub(repl, masked)
    return masked


def _clean_word(token: str) -> str:
    return mask_caption_swears(str(token or "").strip())


def _ends_phrase(token: str) -> bool:
    return bool(re.search(r"[.!?]$", str(token or "").strip()))


def caption_lines_for_window(transcript: dict, start: float, end: float) -> list[dict]:
    words = []
    for segment in transcript.get("segments") or []:
        for word in segment.get("words") or []:
            word_start = float(word.get("start") or 0.0)
            word_end = float(word.get("end") or word_start)
            if word_end <= start or word_start >= end:
                continue
            token = _clean_word(word.get("word") or "")
            if token:
                words.append({"start": word_start, "end": word_end, "word": token})
    chunks = []
    current = []
    for word in words:
        if current:
            gap = float(word["start"]) - float(current[-1]["end"])
            next_text = " ".join(item["word"] for item in current + [word])
            if (
                gap > GAP_SPLIT
                or len(current) >= MAX_WORDS
                or len(next_text) > MAX_CHARS
                or _ends_phrase(current[-1]["word"])
            ):
                chunks.append(current)
                current = []
        current.append(word)
    if current:
        chunks.append(current)
    lines = []
    for chunk in chunks:
        line_start = max(start, chunk[0]["start"])
        line_end = min(end, chunk[-1]["end"])
        lines.append({
            "start": line_start,
            "end": line_end,
            "text": mask_caption_swears(" ".join(item["word"] for item in chunk)),
            "words": [
                {
                    "start": max(start, float(item["start"])),
                    "end": min(end, float(item["end"])),
                    "word": item["word"],
                }
                for item in chunk
            ],
        })
    return lines


def remap_captions_for_segments(
    caption_lines: list[dict],
    segments: list[tuple[float, float]],
) -> list[dict]:
    """Remap source-time caption lines onto stitched clip-local time across multiple segments.

    Lines or words falling inside excised gaps between segments are dropped.
    """
    remapped: list[dict] = []
    offset = 0.0
    for seg_start, seg_end in segments:
        seg_start = float(seg_start)
        seg_end = float(seg_end)
        seg_dur = max(0.0, seg_end - seg_start)
        for line in caption_lines or []:
            line_start = float(line.get("start") or 0.0)
            line_end = float(line.get("end") or line_start)
            if line_end <= seg_start or line_start >= seg_end:
                continue
            clipped_start = max(seg_start, line_start)
            clipped_end = min(seg_end, line_end)
            if clipped_end <= clipped_start:
                continue
            raw_words = line.get("words") or []
            mapped_words = []
            for word in raw_words:
                w_start = float(word.get("start") or line_start)
                w_end = float(word.get("end") or w_start)
                if w_end <= seg_start or w_start >= seg_end:
                    continue
                cw_start = max(seg_start, w_start)
                cw_end = min(seg_end, w_end)
                token = str(word.get("word") or "").strip()
                if token and cw_end >= cw_start:
                    w_item = {
                        "start": round(offset + (cw_start - seg_start), 3),
                        "end": round(offset + (cw_end - seg_start), 3),
                        "word": token,
                    }
                    if word.get("scream"):
                        w_item["scream"] = True
                    if word.get("intensity") is not None:
                        w_item["intensity"] = word["intensity"]
                    mapped_words.append(w_item)
            if raw_words and not mapped_words:
                continue
            item = {
                "start": round(offset + (clipped_start - seg_start), 3),
                "end": round(offset + (clipped_end - seg_start), 3),
                "text": (
                    mask_caption_swears(" ".join(w["word"] for w in mapped_words))
                    if mapped_words
                    else str(line.get("text") or "")
                ),
            }
            if line.get("scream"):
                item["scream"] = True
            if line.get("intensity") is not None:
                item["intensity"] = line["intensity"]
            if mapped_words:
                item["words"] = mapped_words
            remapped.append(item)
        offset += seg_dur
    return remapped


def caption_lines_for_segments(
    transcript: dict,
    segments: list[tuple[float, float]],
) -> list[dict]:
    """Build clip-local caption lines independently per segment so phrases never merge across jump cuts."""
    stitched: list[dict] = []
    offset = 0.0
    for seg_start, seg_end in segments:
        seg_start = float(seg_start)
        seg_end = float(seg_end)
        seg_lines = caption_lines_for_window(transcript, seg_start, seg_end)
        for line in seg_lines:
            item = {
                "start": round(offset + max(0.0, float(line["start"]) - seg_start), 3),
                "end": round(offset + max(0.0, float(line["end"]) - seg_start), 3),
                "text": str(line.get("text") or ""),
                "words": [
                    {
                        "start": round(offset + max(0.0, float(w["start"]) - seg_start), 3),
                        "end": round(offset + max(0.0, float(w["end"]) - seg_start), 3),
                        "word": str(w.get("word") or ""),
                    }
                    for w in (line.get("words") or [])
                ],
            }
            stitched.append(item)
        offset += max(0.0, seg_end - seg_start)
    return stitched


def _ass_time(seconds: float) -> str:
    total = max(0.0, float(seconds))
    hours = int(total // 3600)
    minutes = int((total % 3600) // 60)
    secs = total % 60
    return f"{hours}:{minutes:02d}:{secs:05.2f}"


def _ass_escape(text: str) -> str:
    return (
        str(text or "")
        .replace("\\", r"\\")
        .replace("{", r"\{")
        .replace("}", r"\}")
        .replace("\n", " ")
    )


def _caption_y(layout: str) -> int:
    if layout == "gameplay_stack":
        return STACK_CAPTION_Y
    return FILL_CAPTION_Y


def _caption_font():
    return fonts.load(CAPTION_FONT, CAPTION_SIZE)


def _word_width(font, token: str) -> float:
    if font is None:
        return max(24.0, len(token) * CAPTION_SIZE * 0.62)
    return float(font.getlength(token))


def _word_ink_height(font, token: str) -> float:
    if font is None:
        return float(CAPTION_SIZE)
    box = font.getbbox(token)
    return float(max(1, box[3] - box[1]))


def _word_slots(tokens: list[str]) -> list[dict]:
    font = _caption_font()
    widths = [_word_width(font, token) for token in tokens]
    space = _word_width(font, " ")
    total = sum(widths) + space * max(0, len(tokens) - 1)
    cursor = 540.0 - total / 2.0
    slots = []
    for token, width in zip(tokens, widths):
        slots.append({
            "token": token,
            "cx": cursor + width / 2.0,
            "width": width,
            "ink_h": _word_ink_height(font, token),
        })
        cursor += width + space
    return slots


def highlight_box_for_word(words: list[str], spoken_index: int, y: int) -> tuple[float, float, float, float]:
    tokens = [str(word).upper() for word in words]
    slots = _word_slots(tokens)
    if spoken_index < 0 or spoken_index >= len(slots):
        ink_h = float(CAPTION_SIZE)
        box_h = ink_h + HIGHLIGHT_PAD_TOP + HIGHLIGHT_PAD_BOT
        return 540.0 - 40.0, float(y) - box_h / 2.0, 80.0, box_h
    slot = slots[spoken_index]
    box_w = slot["width"] + HIGHLIGHT_PAD_X * 2
    box_h = slot["ink_h"] + HIGHLIGHT_PAD_TOP + HIGHLIGHT_PAD_BOT
    box_x = slot["cx"] - box_w / 2.0
    box_y = float(y) - box_h / 2.0
    return box_x, box_y, box_w, box_h


def _phrase_words(line: dict) -> list[dict]:
    line_scream = bool(line.get("scream"))
    words = []
    for item in line.get("words") or []:
        token = _clean_word(item.get("word") or "")
        if not token:
            continue
        start = float(item.get("start") or line.get("start") or 0.0)
        end = float(item.get("end") or start)
        words.append({
            "start": start,
            "end": max(end, start + 0.04),
            "word": token,
            "scream": bool(item.get("scream") or line_scream),
        })
    if words:
        return words
    text = mask_caption_swears(str(line.get("text") or "")).strip()
    if not text:
        return []
    start = float(line.get("start") or 0.0)
    end = float(line.get("end") or start + 0.4)
    tokens = text.split()
    if not tokens:
        return []
    span = max(0.08, (end - start) / len(tokens))
    packed = []
    for index, token in enumerate(tokens):
        word_start = start + index * span
        packed.append({
            "start": word_start,
            "end": word_start + span,
            "word": token,
            "scream": line_scream,
        })
    return packed


def _caption_y_for_time(
    t: float,
    layout: str,
    segment_modes: list[dict] | None = None,
) -> int:
    if segment_modes:
        best_seg = None
        for seg in segment_modes:
            s = float(seg.get("start") or 0.0)
            e = float(seg.get("end") or 0.0)
            if s <= t <= e + 0.05:
                best_seg = seg
                break
        if best_seg is None:
            best_seg = min(
                segment_modes,
                key=lambda seg: min(abs(t - float(seg.get("start") or 0.0)), abs(t - float(seg.get("end") or 0.0))),
            )
        mode = str(best_seg.get("mode") or "")
        if mode == "split_stack":
            return STACK_CAPTION_Y
        if mode in {"fullscreen_face", "fullscreen_screen"}:
            return FILL_CAPTION_Y
    return _caption_y(layout)


def write_ass_captions(
    path: Path,
    caption_lines: list[dict],
    layout: str = "",
    scream_effects: bool = True,
    segment_modes: list[dict] | None = None,
) -> Path:
    path = Path(path)
    events = []
    prepared = []
    for line in caption_lines or []:
        words = _phrase_words(line)
        if words:
            prepared.append(words)
    for index, words in enumerate(prepared):
        phrase_start = max(0.0, words[0]["start"] - LEAD_IN)
        phrase_end = words[-1]["end"] + HOLD
        if index + 1 < len(prepared):
            next_start = max(0.0, prepared[index + 1][0]["start"] - LEAD_IN)
            phrase_end = min(phrase_end, next_start)
        phrase_end = max(phrase_end, phrase_start + 0.08)
        tokens = [word["word"].upper() for word in words]
        for word_index, word in enumerate(words):
            start = phrase_start if word_index == 0 else max(phrase_start, word["start"])
            if word_index + 1 < len(words):
                end = max(start + 0.04, words[word_index + 1]["start"])
            else:
                end = phrase_end
            end = min(max(end, start + 0.04), phrase_end)
            y = _caption_y_for_time((start + end) / 2.0, layout, segment_modes)
            slots = _word_slots(tokens)
            is_scream = bool(scream_effects and word.get("scream"))
            box_x, box_y, box_w, box_h = highlight_box_for_word(tokens, word_index, y)
            if is_scream:
                active_slot = slots[word_index]
                pop_anim = r"\fscx116\fscy116\t(0,95,\fscx104\fscy104)"
                events.append(
                    "Dialogue: 0,{start},{end},Caption,,0,0,0,,"
                    "{{\\an5\\pos({cx:.1f},{cy}){anim}\\p1\\c{red}&\\bord0\\shad0}}"
                    "m 0 0 l {w:.1f} 0 {w:.1f} {h:.1f} 0 {h:.1f}{{\\p0}}".format(
                        start=_ass_time(start),
                        end=_ass_time(end),
                        cx=active_slot["cx"],
                        cy=y,
                        anim=pop_anim,
                        red=SCREAM_RED,
                        w=box_w,
                        h=box_h,
                    )
                )
                for other_index, slot in enumerate(slots):
                    token = _ass_escape(slot["token"])
                    if other_index == word_index:
                        override = (
                            r"{\an5\pos(" + f"{slot['cx']:.1f},{y}" + r")"
                            + pop_anim
                            + r"\c" + SCREAM_WHITE + r"&\bord7\3c&H000000&}"
                        )
                    else:
                        override = r"{\an5\pos(" + f"{slot['cx']:.1f},{y}" + r")}"
                    events.append(
                        f"Dialogue: 1,{_ass_time(start)},{_ass_time(end)},Caption,,0,0,0,,{override}{token}"
                    )
            else:
                events.append(
                    "Dialogue: 0,{start},{end},Caption,,0,0,0,,"
                    "{{\\an7\\pos({x:.1f},{y:.1f})\\p1\\c{amber}&\\bord0\\shad0}}"
                    "m 0 0 l {w:.1f} 0 {w:.1f} {h:.1f} 0 {h:.1f}{{\\p0}}".format(
                        start=_ass_time(start),
                        end=_ass_time(end),
                        x=box_x,
                        y=box_y,
                        amber=AMBER,
                        w=box_w,
                        h=box_h,
                    )
                )
                for other_index, slot in enumerate(slots):
                    token = _ass_escape(slot["token"])
                    if other_index == word_index:
                        override = r"{\an5\pos(" + f"{slot['cx']:.1f},{y}" + r")\c" + INK + r"&\bord0}"
                    else:
                        override = r"{\an5\pos(" + f"{slot['cx']:.1f},{y}" + r")}"
                    events.append(
                        f"Dialogue: 1,{_ass_time(start)},{_ass_time(end)},Caption,,0,0,0,,{override}{token}"
                    )
    body = "\n".join(
        [
            "[Script Info]",
            "ScriptType: v4.00+",
            "PlayResX: 1080",
            "PlayResY: 1920",
            "WrapStyle: 2",
            "ScaledBorderAndShadow: yes",
            "",
            "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
            "Style: Caption,Impact,88,&H00E4EFF4,&H000000FF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,7,0,5,40,40,80,1",
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
            *events,
            "",
        ]
    )
    path.write_text(body, encoding="utf-8")
    return path
