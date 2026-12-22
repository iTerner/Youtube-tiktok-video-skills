"""Build paired YouTube Long and TikTok/YouTube Shorts .docx caption files from OOXML templates."""

from __future__ import annotations

import argparse
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
RESOURCES = SKILL_ROOT / "resources"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
YOUTUBE_TITLE_MAX = 100
_AI_DASH_RE = re.compile(r"\s*(?:—+|–+|(?<!\S)-+(?!\S)|--+)\s*")

NAMESPACES = {
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
    "o": "urn:schemas-microsoft-com:office:office",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "v": "urn:schemas-microsoft-com:vml",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "w10": "urn:schemas-microsoft-com:office:word",
    "w": W_NS,
    "wne": "http://schemas.microsoft.com/office/word/2006/wordml",
    "sl": "http://schemas.openxmlformats.org/schemaLibrary/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "pic": "http://schemas.openxmlformats.org/drawingml/2006/picture",
    "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
    "lc": "http://schemas.openxmlformats.org/drawingml/2006/lockedCanvas",
    "dgm": "http://schemas.openxmlformats.org/drawingml/2006/diagram",
    "wps": "http://schemas.microsoft.com/office/word/2010/wordprocessingShape",
    "wpg": "http://schemas.microsoft.com/office/word/2010/wordprocessingGroup",
    "w14": "http://schemas.microsoft.com/office/word/2010/wordml",
    "w15": "http://schemas.microsoft.com/office/word/2012/wordml",
    "w16": "http://schemas.microsoft.com/office/word/2018/wordml",
    "w16cex": "http://schemas.microsoft.com/office/word/2018/wordml/cex",
    "w16cid": "http://schemas.microsoft.com/office/word/2016/wordml/cid",
    "cr": "http://schemas.microsoft.com/office/comments/2020/reactions",
}
for prefix, uri in NAMESPACES.items():
    ET.register_namespace(prefix, uri)


def _dash_replacement(match: re.Match[str]) -> str:
    full = match.string
    start, end = match.span()
    before = full[:start].rstrip()
    after = full[end:].lstrip()
    if not before or not after:
        return ""
    if before[-1] in ",;:!?.-(" or after[0] in ",;:!?.)":
        return " " if before[-1] != "(" and after[0] != ")" else ""
    return ", "


def _clean_single_line(text: str) -> str:
    collapsed = " ".join((text or "").split()).strip()
    if not collapsed:
        return ""
    return " ".join(_AI_DASH_RE.sub(_dash_replacement, collapsed).split()).strip()


def clean_text(text: str, *, preserve_newlines: bool = False) -> str:
    """Normalize whitespace and replace em/en/double dashes with natural punctuation."""
    if not preserve_newlines:
        return _clean_single_line(text)
    raw_lines = re.split(r"\r?\n", text or "")
    out: list[str] = []
    blank_run = 0
    for line in raw_lines:
        cleaned = _clean_single_line(line)
        if not cleaned:
            if out and blank_run == 0:
                out.append("")
                blank_run += 1
        else:
            out.append(cleaned)
            blank_run = 0
    while out and not out[-1]:
        out.pop()
    return "\n".join(out)


def _fmt_chapter_ts(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def build_chapters_block(events_json: Path, script_yaml: Path | None = None) -> str:
    """Generate YouTube chapter lines (``00:00 ...``) from ``plan/events.json`` (+ optional ``script.yaml``)."""
    data = json.loads(Path(events_json).read_text(encoding="utf-8"))
    beats = data.get("beats") or []
    if not beats:
        return ""
    labels_by_id: dict[str, str] = {}
    if script_yaml is not None and Path(script_yaml).is_file():
        import yaml

        raw = yaml.safe_load(Path(script_yaml).read_text(encoding="utf-8")) or {}
        for unit in raw.get("units") or []:
            title = str(unit.get("title") or "").strip()
            for beat in unit.get("beats") or []:
                bid = str(beat.get("id") or "").strip()
                if bid and title and bid not in labels_by_id:
                    labels_by_id[bid] = title
    chapters: list[tuple[float, str]] = []
    seen_labels: set[str] = set()
    for idx, b in enumerate(beats):
        bid = str(b.get("id") or "").strip()
        start = 0.0 if idx == 0 else float(b.get("start", 0.0))
        label = labels_by_id.get(bid) or bid.replace("_", " ").title()
        if label in seen_labels:
            continue
        # YouTube requires >= 10 s between chapters
        if chapters and (start - chapters[-1][0]) < 10.0:
            continue
        seen_labels.add(label)
        chapters.append((start, label))
    if len(chapters) < 3:
        return ""
    return "\n".join(f"{_fmt_chapter_ts(t)} {name}" for t, name in chapters)


def enforce_youtube_title(title: str, max_len: int = YOUTUBE_TITLE_MAX) -> str:
    """Ensure a YouTube title is non-empty and <= 100 characters cleanly at a word boundary."""
    clean = clean_text(title)
    if not clean:
        raise ValueError("YouTube title must not be empty")
    if len(clean) <= max_len:
        return clean
    raise ValueError(f"YouTube title exceeds {max_len} chars ({len(clean)}): {clean!r}")


def _set_paragraph_text(para: ET.Element, text: str) -> None:
    t_nodes = para.findall(f".//{{{W_NS}}}t")
    if not t_nodes:
        raise ValueError("Template paragraph lacks <w:t>")
    lines = text.split("\n")
    t_nodes[0].text = lines[0]
    t_nodes[0].set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    for extra in t_nodes[1:]:
        extra.text = ""
    if len(lines) > 1:
        parent_map = {child: parent for parent in para.iter() for child in parent}
        run = parent_map.get(t_nodes[0])
        if run is not None:
            for line in lines[1:]:
                ET.SubElement(run, f"{{{W_NS}}}br")
                t_el = ET.SubElement(run, f"{{{W_NS}}}t")
                t_el.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                t_el.text = line


def _write_docx_from_template(template: Path, dest: Path, paragraphs: list[str]) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(template, "r") as zin:
        root = ET.fromstring(zin.read("word/document.xml"))
        body = root.find(f"{{{W_NS}}}body")
        paras = body.findall(f"{{{W_NS}}}p")
        if len(paras) < len(paragraphs):
            raise ValueError(f"Template {template} has only {len(paras)} paragraphs; need {len(paragraphs)}")
        for i, text in enumerate(paragraphs):
            _set_paragraph_text(paras[i], text)
        updated_xml = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                data = updated_xml if item.filename == "word/document.xml" else zin.read(item.filename)
                zout.writestr(item, data)


def build_long_docx(dest: Path, title: str, description: str, *, chapters: str = "") -> Path:
    """Write a long-video caption .docx with `title:` and multi-line `description:` paragraphs."""
    yt_title = enforce_youtube_title(title)
    yt_desc = clean_text(description, preserve_newlines=True)
    if not yt_desc:
        raise ValueError("Long description must not be empty")
    if chapters.strip() and "00:00" not in yt_desc:
        yt_desc = f"{yt_desc}\n\nChapters:\n{chapters.strip()}"
    _write_docx_from_template(
        RESOURCES / "long_template.docx",
        Path(dest),
        [f"title: {yt_title}", f"description: {yt_desc}"],
    )
    return Path(dest)


def build_short_docx(dest: Path, tiktok_title: str, youtube_title: str, youtube_description: str) -> Path:
    """Write a shorts caption .docx with `tiktok_title:`, `youtube_shorts_title:`, and `youtube_shorts_description:`."""
    tt_title = clean_text(tiktok_title)
    yt_title = enforce_youtube_title(youtube_title)
    yt_desc = clean_text(youtube_description, preserve_newlines=True)
    if not tt_title or not yt_desc:
        raise ValueError("TikTok title and YouTube Shorts description must not be empty")
    _write_docx_from_template(
        RESOURCES / "short_template.docx",
        Path(dest),
        [
            f"tiktok_title: {tt_title}",
            f"youtube_shorts_title: {yt_title}",
            f"youtube_shorts_description: {yt_desc}",
        ],
    )
    return Path(dest)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", type=Path, required=True, help="JSON file with long and short caption fields")
    parser.add_argument("--long-out", type=Path, required=True, help="Destination .docx for long video")
    parser.add_argument("--short-out", type=Path, required=True, help="Destination .docx for short reel")
    parser.add_argument("--long-events", type=Path, default=None, help="Optional plan/events.json to auto-generate YouTube chapters")
    parser.add_argument("--long-script", type=Path, default=None, help="Optional script.yaml for clean unit chapter titles")
    args = parser.parse_args()
    data = json.loads(args.spec.read_text(encoding="utf-8"))
    chapters = build_chapters_block(args.long_events, args.long_script) if args.long_events else ""
    build_long_docx(args.long_out, data["long"]["title"], data["long"]["description"], chapters=chapters)
    build_short_docx(
        args.short_out,
        data["short"]["tiktok_title"],
        data["short"]["youtube_shorts_title"],
        data["short"]["youtube_shorts_description"],
    )
    print(f"Wrote {args.long_out} and {args.short_out}")


if __name__ == "__main__":
    main()
