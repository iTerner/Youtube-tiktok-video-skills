import re
from pathlib import Path

from PIL import Image, ImageDraw

from tools import fonts

_ABSURD_IMPACT_WORDS = frozenset({
    "panicked", "panic", "melt", "melted", "hijacked", "cooked", "crashed",
    "exploded", "unhinged", "insane", "immediately", "literally", "refused",
    "destroyed", "screamed", "broke", "lost", "fired", "scammed", "dystopian",
    "wrong", "bank", "infinite", "chaos", "speechless", "absurd", "freaked",
    "rage", "clutched", "limits", "attacked", "attacks", "swarm", "swarmed",
    "cursed", "impossible", "disaster", "banned", "deleted", "ruined",
})

_NORMAL_INK = (14, 14, 14, 255)
_EMPHASIS_INK = (217, 30, 24, 255)

# Matches emoji clusters (base emoji + optional VS16/skin tone/ZWJ sequences)
_EMOJI_RUN_RE = re.compile(
    r"("
    r"(?:[\U0001F1E6-\U0001F1FF]{2}"
    r"|[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U00002300-\U000023FF]"
    r"(?:[\uFE0F\U0001F3FB-\U0001F3FF])*"
    r"(?:\u200D[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U00002300-\U000023FF]"
    r"(?:[\uFE0F\U0001F3FB-\U0001F3FF])*)*)"
    r"+)"
)


def split_emoji_runs(text: str) -> list[tuple[str, bool]]:
    """Split text into [(segment, is_emoji), ...] runs."""
    raw = str(text or "")
    if not raw:
        return []
    runs: list[tuple[str, bool]] = []
    cursor = 0
    for match in _EMOJI_RUN_RE.finditer(raw):
        if match.start() > cursor:
            runs.append((raw[cursor : match.start()], False))
        runs.append((match.group(0), True))
        cursor = match.end()
    if cursor < len(raw):
        runs.append((raw[cursor:], False))
    return runs


_STAR_WRAP_RE = re.compile(r'^([("\'\[¿¡]*)\*([^*]+)\*([)"\'\].,!?:;…]*)$')


def _parse_word_emphasis(word: str, style: str) -> tuple[str, bool]:
    raw = str(word or "")
    star_match = _STAR_WRAP_RE.match(raw)
    if star_match:
        cleaned = f"{star_match.group(1)}{star_match.group(2)}{star_match.group(3)}"
        return cleaned, (style == "absurd")
    if style != "absurd":
        return raw, False
    # Never emphasize pure emoji tokens
    if _EMOJI_RUN_RE.fullmatch(raw):
        return raw, False
    alpha = re.sub(r"[^A-Za-z]", "", raw)
    if len(alpha) >= 3 and alpha.isupper():
        return raw, True
    if alpha.lower() in _ABSURD_IMPACT_WORDS:
        return raw, True
    return raw, False


def _run_width(segment: str, is_emoji: bool, text_font, emoji_size: int) -> float:
    if is_emoji:
        return float(fonts.emoji_image(segment, emoji_size).width)
    return float(text_font.getlength(segment))


def _measure_token(word: str, text_font, emph_font, emoji_size, style: str) -> float:
    clean, is_emph = _parse_word_emphasis(word, style)
    active_font = emph_font if (is_emph and emph_font is not None) else text_font
    return sum(
        _run_width(seg, is_emj, active_font, emoji_size)
        for seg, is_emj in split_emoji_runs(clean)
    )


def _measure_line(line: str, text_font, emoji_size, emph_font=None, style: str = "classic") -> float:
    if style != "absurd" or emph_font is None:
        cleaned_line = " ".join(_parse_word_emphasis(w, "classic")[0] for w in str(line or "").split())
        return sum(
            _run_width(seg, is_emj, text_font, emoji_size)
            for seg, is_emj in split_emoji_runs(cleaned_line)
        )
    words = str(line or "").split()
    if not words:
        return 0.0
    space_w = _run_width(" ", False, text_font, emoji_size)
    total = 0.0
    for idx, word in enumerate(words):
        if idx > 0:
            total += space_w
        total += _measure_token(word, text_font, emph_font, emoji_size, style)
    return total


def _split_oversized_word(
    word: str,
    text_font,
    emoji_size,
    max_text_width: int,
    emph_font=None,
    style: str = "classic",
) -> list[str]:
    if _measure_line(word, text_font, emoji_size, emph_font=emph_font, style=style) <= max_text_width:
        return [word]
    clean, _ = _parse_word_emphasis(word, style)
    units: list[str] = []
    for seg, is_emj in split_emoji_runs(clean):
        if is_emj:
            units.append(seg)
        else:
            units.extend(list(seg))
    parts: list[str] = []
    cur = ""
    for unit in units:
        cand = cur + unit
        if cur and _measure_line(cand, text_font, emoji_size, emph_font=emph_font, style="classic") > max_text_width:
            parts.append(cur)
            cur = unit
        else:
            cur = cand
    if cur:
        parts.append(cur)
    return parts or [clean]


def wrap_hook_lines(
    text: str,
    text_font,
    emoji_size,
    max_text_width: int,
    emph_font=None,
    style: str = "classic",
) -> list[str]:
    words = str(text or "").strip().split()
    if not words:
        return []
    expanded: list[str] = []
    for word in words:
        expanded.extend(
            _split_oversized_word(
                word, text_font, emoji_size, max_text_width, emph_font=emph_font, style=style
            )
        )
    lines: list[str] = []
    current = expanded[0]
    for word in expanded[1:]:
        candidate = f"{current} {word}"
        if _measure_line(candidate, text_font, emoji_size, emph_font=emph_font, style=style) <= max_text_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def render_hook_card(
    text: str,
    dest: Path,
    max_width: int = 920,
    font_size: int = 62,
    pad_x: int = 26,
    pad_y: int = 10,
    radius: int = 18,
    style: str = "absurd",
) -> tuple[Path, int, int]:
    """Render a TikTok-native per-line tight white pill hook title PNG with native color emojis.

    ``style="absurd"`` (default) uses chunky display typography with mixed-scale crimson-red
    emphasis on power/ALL-CAPS/*starred* words, larger color emojis, and a subtle playful tilt.
    ``style="classic"`` renders a clean uniform bold sans-serif pill.
    """
    # "*full access*" emphasizes both words: every word gets its own stars.
    text = re.sub(r"\*([^*]+)\*", lambda m: " ".join(f"*{w}*" for w in m[1].split()), str(text or ""))
    clean = " ".join(text.split())
    if not clean:
        raise ValueError("Hook title text cannot be empty.")
    eff_style = "classic" if str(style or "").lower() == "classic" else "absurd"

    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)

    size = int(font_size)
    inner_max = max(200, int(max_width) - 2 * pad_x)

    def _build_fonts(sz: int):
        absurd = eff_style == "absurd"
        text = fonts.load(fonts.BLACK if absurd else fonts.BOLD, sz)
        emphasis = fonts.load(fonts.IMPACT, round(sz * 1.32)) if absurd else text
        return text, emphasis, round(sz * (1.15 if absurd else 1.0))

    text_font, emph_font, emoji_size = _build_fonts(size)
    lines = wrap_hook_lines(clean, text_font, emoji_size, inner_max, emph_font=emph_font, style=eff_style)
    line_widths = [
        _measure_line(line, text_font, emoji_size, emph_font=emph_font, style=eff_style)
        for line in lines
    ]

    # Shrink font only if text wraps beyond 3 lines or any line still exceeds inner_max
    while (len(lines) > 3 or (line_widths and max(line_widths) > inner_max)) and size > 32:
        size -= 4
        text_font, emph_font, emoji_size = _build_fonts(size)
        lines = wrap_hook_lines(clean, text_font, emoji_size, inner_max, emph_font=emph_font, style=eff_style)
        line_widths = [
            _measure_line(line, text_font, emoji_size, emph_font=emph_font, style=eff_style)
            for line in lines
        ]

    # Measure true visual ink bounds for balanced vertical centering inside each pill
    has_emph = eff_style == "absurd" and any(
        _parse_word_emphasis(w, eff_style)[1] for line in lines for w in line.split()
    )
    row_scale = 1.28 if has_emph else 1.18
    row_text_h = int(round(size * row_scale))
    pill_h = row_text_h + 2 * pad_y
    # Slight vertical overlap (3px) fuses consecutive TikTok-style line pills seamlessly
    line_step = max(row_text_h + pad_y, pill_h - 3)

    pill_widths = [
        min(int(max_width), max(120, int(round(lw)) + 2 * pad_x))
        for lw in line_widths
    ]
    max_pill_w = max(pill_widths) if pill_widths else 240

    margin = 4
    canvas_w = max_pill_w + margin * 2
    canvas_h = (pill_h + max(0, len(lines) - 1) * line_step) + margin * 2

    img = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Pass 1: draw tight per-line white rounded pills (TikTok native style)
    pill_rects: list[tuple[float, float, float, float]] = []
    for idx, pw in enumerate(pill_widths):
        px0 = (canvas_w - pw) / 2.0
        px1 = px0 + pw
        py0 = float(margin + idx * line_step)
        py1 = py0 + pill_h
        pill_rects.append((px0, py0, px1, py1))
        draw.rounded_rectangle(
            (px0, py0, px1, py1),
            radius=min(radius, pill_h // 2),
            fill=(255, 255, 255, 255),
        )

    # Bridge the narrow seam between adjacent pills so there are no tiny white pinholes
    for idx in range(len(pill_rects) - 1):
        ax0, _, ax1, ay1 = pill_rects[idx]
        bx0, by0, bx1, _ = pill_rects[idx + 1]
        bridge_x0 = max(ax0, bx0) + min(radius, 12)
        bridge_x1 = min(ax1, bx1) - min(radius, 12)
        if bridge_x1 > bridge_x0:
            draw.rectangle(
                (bridge_x0, by0 - 4, bridge_x1, ay1 + 4),
                fill=(255, 255, 255, 255),
            )

    # Pass 2: draw bold dark text, mixed-scale crimson emphasis words & native color emojis
    space_w = _run_width(" ", False, text_font, emoji_size)
    for idx, (line, lw) in enumerate(zip(lines, line_widths)):
        _, py0, _, _ = pill_rects[idx]
        x_cursor = (canvas_w - lw) / 2.0
        base_text_y = py0 + pad_y + (int(round(size * 0.08)) if has_emph else -int(round(size * 0.04)))
        if eff_style == "absurd":
            words = line.split()
            for w_idx, raw_word in enumerate(words):
                if w_idx > 0:
                    x_cursor += space_w
                tok, is_emph = _parse_word_emphasis(raw_word, eff_style)
                active_font = emph_font if is_emph else text_font
                ink = _EMPHASIS_INK if is_emph else _NORMAL_INK
                word_y = (py0 + pad_y - int(round(size * 0.06))) if is_emph else base_text_y
                for seg, is_emj in split_emoji_runs(tok):
                    if is_emj:
                        glyph = fonts.emoji_image(seg, emoji_size)
                        img.alpha_composite(glyph, (round(x_cursor), round(py0 + (pill_h - glyph.height) / 2)))
                    else:
                        draw.text((x_cursor, word_y), seg, font=active_font, fill=ink)
                    x_cursor += _run_width(seg, is_emj, active_font, emoji_size)
        else:
            cleaned_line = " ".join(_parse_word_emphasis(w, "classic")[0] for w in line.split())
            for seg, is_emj in split_emoji_runs(cleaned_line):
                if is_emj:
                    glyph = fonts.emoji_image(seg, emoji_size)
                    img.alpha_composite(glyph, (round(x_cursor), round(py0 + (pill_h - glyph.height) / 2)))
                else:
                    draw.text((x_cursor, base_text_y), seg, font=text_font, fill=_NORMAL_INK)
                x_cursor += _run_width(seg, is_emj, text_font, emoji_size)

    # Subtle playful tilt in absurd mode when rotated dimensions remain comfortably inside bounds
    if eff_style == "absurd" and len(lines) >= 1:
        tilted = img.rotate(2.0, resample=Image.BICUBIC, expand=True)
        if tilted.width <= min(960, int(max_width) + 40):
            img = tilted
            canvas_w, canvas_h = img.size

    img.save(dest, format="PNG")
    return dest, canvas_w, canvas_h
