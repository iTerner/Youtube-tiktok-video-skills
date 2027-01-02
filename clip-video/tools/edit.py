import json
import shutil
import subprocess
import sys
from pathlib import Path

from tools import fonts
from tools.audio_energy import annotate_scream_captions
from tools.captions import FILL_CAPTION_Y, STACK_CAPTION_Y, write_ass_captions
from tools.framing import FramingPlan, build_plan, plan_filter, segment_filter
from tools.hook_card import render_hook_card

CHAT_CROP_FRACTION = 0.12
# TikTok and YouTube play at about -14 LUFS. A quiet stream loses the viewer before the hook.
LOUDNESS = "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000"
TITLE_FONT = fonts.IMPACT
TITLE_SIZE = 76
TITLE_COLOR = "0xF4EFE4"
AMBER = "0xF0B429"


def _write_drawtext_file(path: Path, text: str) -> Path:
    path = Path(path)
    path.write_text(str(text or ""), encoding="utf-8")
    return path


def _even(value: int) -> int:
    value = int(value)
    return value if value % 2 == 0 else value - 1


def _video_size(path: Path) -> tuple[int, int]:
    raw = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height",
            "-of", "csv=p=0", str(path),
        ],
        text=True,
    )
    width, height = raw.strip().split(",")[:2]
    return int(width), int(height)


def _video_duration(path: Path) -> float:
    try:
        raw = subprocess.check_output(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration",
                "-of", "csv=p=0", str(path),
            ],
            text=True,
        )
        return max(0.0, float(raw.strip().splitlines()[0]))
    except Exception:
        return 0.0


def _validate_caption_timestamps(caption_lines: list[dict], clip_duration: float) -> None:
    """Guard against accidentally passing un-offset source timestamps to export_vertical."""
    if not caption_lines or clip_duration <= 0.0:
        return
    starts = [
        float(line.get("start") or 0.0)
        for line in caption_lines
        if str(line.get("text") or "").strip() or (line.get("words") or [])
    ]
    if starts and min(starts) >= clip_duration:
        raise ValueError(
            f"Caption timestamps start at {min(starts):.2f}s which exceeds clip duration "
            f"{clip_duration:.2f}s. Convert captions to clip-local time before export."
        )


def _clamp_box(x: int, y: int, w: int, h: int, width: int, height: int) -> tuple[int, int, int, int]:
    w = max(2, min(_even(w), _even(width)))
    h = max(2, min(_even(h), _even(height)))
    x = max(0, min(_even(x), width - w))
    y = max(0, min(_even(y), height - h))
    return x, y, w, h


def _remap_facecam(facecam: dict | None, left: int, crop_w: int, src_w: int) -> dict | None:
    if not facecam:
        return None
    x = (float(facecam["x"]) * src_w - left) / crop_w
    w = float(facecam["w"]) * src_w / crop_w
    y = float(facecam["y"])
    h = float(facecam["h"])
    x2 = min(1.0, max(0.0, x + w))
    x = min(1.0, max(0.0, x))
    w = max(0.0, x2 - x)
    if w <= 0 or h <= 0:
        return None
    return {"x": x, "y": y, "w": w, "h": h}


def _cover_crop_filter(width: int = 1080, height: int = 1920) -> str:
    return (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height}"
    )


def _face_window(width: int, height: int, facecam: dict | None) -> tuple[int, int, int, int]:
    if width / height > 9 / 16:
        crop_h = height
        crop_w = int(round(height * 9 / 16))
    else:
        crop_w = width
        crop_h = int(round(width * 16 / 9))
    crop_w = max(2, min(_even(crop_w), _even(width)))
    crop_h = max(2, min(_even(crop_h), _even(height)))
    if facecam:
        cx = (float(facecam["x"]) + float(facecam["w"]) / 2) * width
        cy = (float(facecam["y"]) + float(facecam["h"]) / 2) * height
    else:
        cx, cy = width / 2, height / 2
    x = int(round(cx - crop_w / 2))
    y = int(round(cy - crop_h / 2))
    return _clamp_box(x, y, crop_w, crop_h, width, height)


def _fill_filter(src: Path, layout: str, facecam: dict | None, keep_chat: bool) -> str:
    """Filter chain for every layout that fills the frame with one picture."""
    width, height = _video_size(src)
    prefix = ""
    if not keep_chat:
        left = _even(int(round(width * CHAT_CROP_FRACTION)))
        crop_w = _even(width - 2 * left)
        if crop_w >= 2:
            prefix = f"crop={crop_w}:{height}:{left}:0,"
            facecam = _remap_facecam(facecam, left, crop_w, width)
            width = crop_w
    if layout == "chat_face" or (layout == "irl_fill" and facecam):
        x, y, w, h = _face_window(width, height, facecam)
        prefix += f"crop={w}:{h}:{x}:{y},"
    return f"{prefix}{_cover_crop_filter()},fps=60"


def resolve_layout(src: Path, layout: str, plan: FramingPlan | None = None) -> tuple[str, FramingPlan | None]:
    """The layout to use, with its framing plan when the layout is a split screen."""
    if layout != "gameplay_stack":
        return layout, None
    plan = plan or build_plan(src)
    if plan.is_split:
        return layout, plan
    print(
        f"layout warning: no facecam detected anywhere in {Path(src).name}; "
        "downgrading gameplay_stack -> gameplay_crop",
        file=sys.stderr,
    )
    return "gameplay_crop", None


def export_clean_frame(
    src: Path,
    dest: Path,
    layout: str,
    timestamp: float,
    facecam: dict | None = None,
    keep_chat: bool = False,
    plan: FramingPlan | None = None,
) -> Path:
    """One frame of the clip without captions or titles, for the cover."""
    src, dest = Path(src), Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    timestamp = max(0.0, float(timestamp))
    layout, plan = resolve_layout(src, layout, plan)
    if plan:
        graph = segment_filter(plan.at(timestamp), "0:v", "outv")
    else:
        graph = f"[0:v]{_fill_filter(src, layout, facecam, keep_chat)}[outv]"
    subprocess.check_call(
        [
            "ffmpeg", "-y", "-ss", str(timestamp), "-i", str(src.resolve()),
            "-filter_complex", graph, "-map", "[outv]", "-frames:v", "1", str(dest.resolve()),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return dest


def _hook_card_y(
    layout: str,
    card_h: int,
    title_text: str,
    credit_text: str,
    credit_y: int,
    underline_y: int,
) -> int:
    """Place the TikTok-style hook title in the viewer's natural eye-line (matching viral references)."""
    if title_text:
        min_y = (credit_y + 38) if credit_text else (underline_y + 24)
    else:
        min_y = (credit_y + 42) if credit_text else 80
    if layout == "gameplay_stack":
        # Anchor just above the caption band (STACK_CAPTION_Y=722, top of caption ~656) near the split seam
        target_bottom = STACK_CAPTION_Y - 88
        preferred_y = target_bottom - int(card_h)
        max_y = max(min_y, target_bottom - int(card_h))
        return max(min_y, min(preferred_y, max_y))
    # Full-frame layouts: upper-middle eye-line, well clear of FILL_CAPTION_Y (1280)
    preferred_y = max(min_y, 360)
    max_y = max(min_y, FILL_CAPTION_Y - int(card_h) - 180)
    return max(min_y, min(preferred_y, max_y))


def export_vertical(
    src: Path,
    dest: Path,
    layout: str,
    title: str,
    caption_lines: list[dict],
    facecam: dict | None = None,
    keep_chat: bool = False,
    source_credit: str = "",
    hook_title: str = "",
    hook_duration: float = 5.0,
    hook_style: str = "absurd",
    red_phrases: list[str] | None = None,
    plan: FramingPlan | None = None,
) -> Path:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    src = Path(src)
    _validate_caption_timestamps(caption_lines, _video_duration(src))
    layout, plan = resolve_layout(src, layout, plan)
    graph = plan_filter(plan) if plan else f"[0:v]{_fill_filter(src, layout, facecam, keep_chat)}[stacked]"
    # ffmpeg runs in the output folder and gets only short names: a folder name with an
    # apostrophe, a colon or a space would break the filter text.
    font_dir = dest.with_name(dest.stem + "_fonts")
    font_dir.mkdir(exist_ok=True)
    # copyfile, not copy2: macOS protects its system fonts, and copy2 copies the protection.
    shutil.copyfile(TITLE_FONT, font_dir / TITLE_FONT.name)
    font = f"{font_dir.name}/{TITLE_FONT.name}"
    title_text = str(title or "").strip()
    hook_text = str(hook_title or "").strip()
    hook_dur = max(1.0, min(10.0, float(hook_duration or 5.0)))

    post_filters: list[str] = []
    title_y = 42 if layout == "gameplay_stack" else 80
    underline_y = title_y
    credit_y = title_y

    if title_text:
        title_file = _write_drawtext_file(dest.with_name(dest.stem + "_title.txt"), title_text)
        for title_size in range(TITLE_SIZE, 48, -4):
            left, top, right, bottom = fonts.load(TITLE_FONT, title_size).getbbox(title_text)
            title_w, title_h = right - left, bottom - top
            if title_w <= 980:
                break
        underline_w = max(120, min(int(title_w * 0.42), 220))
        underline_y = int(title_y + title_h + 16)
        post_filters.extend([
            f"drawtext=expansion=none:fontfile={font}:textfile={title_file.name}:x=(w-text_w)/2:y={title_y}:fontsize={title_size}:fontcolor={TITLE_COLOR}:borderw=5:bordercolor=black",
            f"drawbox=x=(iw-{underline_w})/2:y={underline_y}:w={underline_w}:h=6:color={AMBER}:t=fill",
        ])

    credit_text = str(source_credit or "").strip()
    if credit_text:
        credit_file = _write_drawtext_file(dest.with_name(dest.stem + "_credit.txt"), credit_text.upper())
        credit_y = (underline_y + 14) if title_text else (36 if layout == "gameplay_stack" else 64)
        post_filters.append(
            f"drawtext=expansion=none:fontfile={font}:textfile={credit_file.name}:x=(w-text_w)/2:y={credit_y}:fontsize=24:fontcolor={TITLE_COLOR}@0.78:borderw=2:bordercolor=black@0.78"
        )

    ass_path = dest.with_name(dest.stem + "_captions.ass")
    sub_filter = ""
    if caption_lines:
        try:
            annotated_captions = annotate_scream_captions(
                src, caption_lines, red_phrases=red_phrases
            )
        except Exception:
            annotated_captions = caption_lines
        segment_modes = [{"start": s.start, "end": s.end, "mode": s.mode} for s in plan.segments] if plan else None
        write_ass_captions(ass_path, annotated_captions, layout=layout, segment_modes=segment_modes)
        sub_filter = f"subtitles={ass_path.name}:fontsdir={font_dir.name}"

    hook_png = dest.with_name(dest.stem + "_hook.png")
    inputs = ["-i", str(src.resolve())]
    try:
        graph += f";[stacked]{','.join(post_filters) or 'null'}[base]"
        if hook_text:
            _, _, card_h = render_hook_card(hook_text, hook_png, style=hook_style)
            hook_y = _hook_card_y(layout, card_h, title_text, credit_text, credit_y, underline_y)
            inputs += ["-i", str(hook_png.resolve())]
            graph += f";[base][1:v]overlay=x=(W-w)/2:y={hook_y}:enable='between(t,0,{hook_dur:.2f})'[hooked]"
        else:
            graph += ";[base]null[hooked]"
        graph += f";[hooked]{sub_filter or 'null'}[outv]"
        subprocess.check_call(
            [
                "ffmpeg", "-y", *inputs,
                "-filter_complex", graph,
                "-map", "[outv]", "-map", "0:a?",
                "-c:v", "libx264", "-preset", "superfast", "-crf", "18", "-pix_fmt", "yuv420p", "-af", LOUDNESS, "-c:a", "aac",
                str(dest.resolve()),
            ],
            cwd=str(dest.parent.resolve()),
        )
    finally:
        for leftover in dest.parent.glob(dest.stem + "_*.txt"):
            leftover.unlink()
        if hook_png.exists():
            hook_png.unlink()
        if ass_path.exists():
            ass_path.unlink()
        if font_dir.exists():
            shutil.rmtree(font_dir)
    return dest


def probe_export(path: Path) -> dict:
    raw = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height,r_frame_rate,duration",
            "-show_entries", "format=duration",
            "-of", "json", str(path),
        ],
        text=True,
    )
    data = json.loads(raw)
    stream = data["streams"][0]
    num, den = stream["r_frame_rate"].split("/")
    fps = float(num) / float(den or 1)
    duration = float(stream.get("duration") or data.get("format", {}).get("duration") or 0)
    return {
        "width": int(stream["width"]),
        "height": int(stream["height"]),
        "fps": fps,
        "duration": duration,
    }
