"""Automated video/audio QA checks and visual contact-sheet builder for Studio v3."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, field
import json
import math
from pathlib import Path
import subprocess
import tempfile
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from studio_v3.config import SafeZone, StudioConfig, load_config
from studio_v3.contrast import MIN_SHAPE_CONTRAST, MIN_TEXT_CONTRAST

# Signature obsidian backdrop RGB (#040712)
_OBSIDIAN_RGB = np.array([4.0, 7.0, 18.0], dtype=np.float32)


@dataclass(frozen=True)
class QAIssue:
    code: str
    severity: str
    detail: str


@dataclass
class QAReport:
    passed: bool
    width: int
    height: int
    fps: str
    video_duration_s: float
    audio_duration_s: float
    av_drift_ms: float
    frame0_non_blank: bool
    issues: list[QAIssue] = field(default_factory=list)
    sheets: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "width": self.width,
            "height": self.height,
            "fps": self.fps,
            "video_duration_s": round(self.video_duration_s, 4),
            "audio_duration_s": round(self.audio_duration_s, 4),
            "av_drift_ms": round(self.av_drift_ms, 2),
            "frame0_non_blank": self.frame0_non_blank,
            "issues": [asdict(i) for i in self.issues],
            "sheets": list(self.sheets),
        }


def _run_cmd(args: list[str]) -> str:
    res = subprocess.run(args, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"{args[0]} failed (exit {res.returncode}): {res.stderr[-1200:]}")
    return res.stdout


def probe_media(path: Path) -> dict[str, Any]:
    """Probe a media file with ffprobe and return structured video/audio metadata."""
    target = Path(path)
    if not target.is_file():
        raise FileNotFoundError(f"Media file not found: {target}")

    raw = _run_cmd(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_format",
            "-show_streams",
            "-of",
            "json",
            str(target),
        ]
    )
    payload = json.loads(raw)
    fmt_info = payload.get("format", {})
    streams = payload.get("streams", [])

    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    duration_s = float(fmt_info.get("duration") or 0.0)
    if duration_s <= 0.0 and v_stream and v_stream.get("duration"):
        duration_s = float(v_stream["duration"])
    elif duration_s <= 0.0 and a_stream and a_stream.get("duration"):
        duration_s = float(a_stream["duration"])

    info: dict[str, Any] = {
        "path": str(target),
        "duration": duration_s,
        "width": int(v_stream["width"]) if v_stream and v_stream.get("width") else 0,
        "height": int(v_stream["height"]) if v_stream and v_stream.get("height") else 0,
        "r_frame_rate": str(v_stream.get("r_frame_rate", "0/0")) if v_stream else "0/0",
        "avg_frame_rate": str(v_stream.get("avg_frame_rate", "0/0")) if v_stream else "0/0",
        "video_codec": str(v_stream.get("codec_name", "")) if v_stream else "",
        "pix_fmt": str(v_stream.get("pix_fmt", "")) if v_stream else "",
        "video_duration": float(v_stream["duration"]) if v_stream and v_stream.get("duration") else duration_s,
        "sample_rate": int(a_stream["sample_rate"]) if a_stream and a_stream.get("sample_rate") else 0,
        "channels": int(a_stream["channels"]) if a_stream and a_stream.get("channels") else 0,
        "audio_sample_rate": int(a_stream["sample_rate"]) if a_stream and a_stream.get("sample_rate") else 0,
        "audio_channels": int(a_stream["channels"]) if a_stream and a_stream.get("channels") else 0,
        "audio_codec": str(a_stream.get("codec_name", "")) if a_stream else "",
        "audio_duration": float(a_stream["duration"]) if a_stream and a_stream.get("duration") else 0.0,
    }
    return info


def check_static_holds(
    motion_log: list[dict[str, Any]],
    duration_s: float,
    max_hold_s: float,
) -> list[QAIssue]:
    """Flag intervals without logged animation exceeding `max_hold_s` seconds."""
    issues: list[QAIssue] = []
    dur = max(0.0, float(duration_s))
    limit = float(max_hold_s)
    if dur <= 0.0 or limit <= 0.0:
        return issues

    intervals: list[tuple[float, float]] = []
    for entry in motion_log:
        s = max(0.0, min(dur, float(entry.get("start", 0.0))))
        e = max(s, min(dur, float(entry.get("end", s))))
        intervals.append((s, e))

    intervals.sort(key=lambda pair: (pair[0], pair[1]))

    merged: list[tuple[float, float]] = []
    for s, e in intervals:
        if not merged or s > merged[-1][1] + 1e-4:
            merged.append((s, e))
        else:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))

    gaps: list[tuple[float, float]] = []
    cursor = 0.0
    for s, e in merged:
        if s > cursor:
            gaps.append((cursor, s))
        cursor = max(cursor, e)
    if dur > cursor:
        gaps.append((cursor, dur))

    for g_start, g_end in gaps:
        span = g_end - g_start
        if span > limit + 1e-4:
            issues.append(
                QAIssue(
                    code="long_static_hold",
                    severity="warning",
                    detail=(
                        f"Static hold of {span:.2f}s ({g_start:.2f}s..{g_end:.2f}s) "
                        f"exceeds max_static_hold_s={limit:.2f}s"
                    ),
                )
            )
    return issues


def check_geometry_layout(
    geometry_log: list[dict[str, Any]],
    width: int,
    height: int,
    fmt: str,
    safe_zone: SafeZone,
    *,
    edge_margin_px: float = 16.0,
) -> list[QAIssue]:
    """Flag edge clipping, text/badge overlaps, low-contrast elements, and Shorts danger-zone violations."""
    issues: list[QAIssue] = []
    seen: set[tuple[Any, ...]] = set()
    w = float(width)
    h = float(height)
    margin = float(edge_margin_px)

    for snap in geometry_log:
        if not isinstance(snap, dict):
            continue
        t = float(snap.get("t", 0.0))
        beat_id = str(snap.get("beat_id", ""))
        raw_objects = snap.get("objects")
        if not isinstance(raw_objects, list):
            continue

        valid_objs: list[tuple[str, str, float, float, float, float]] = []
        for obj in raw_objects:
            if not isinstance(obj, dict):
                continue
            kind = str(obj.get("kind", ""))
            if kind == "decor":
                continue
            box = obj.get("box_px")
            if not isinstance(box, (list, tuple)) or len(box) != 4:
                continue
            x0, y0, x1, y1 = float(box[0]), float(box[1]), float(box[2]), float(box[3])
            if x1 <= x0 or y1 <= y0:
                continue
            label = str(obj.get("label", ""))
            valid_objs.append((label, kind, x0, y0, x1, y1))

            if obj.get("text_overflows_box") is True:
                key = ("text_overflows_box", beat_id, label)
                if key not in seen:
                    seen.add(key)
                    pad_info = ""
                    if obj.get("box_padding_px") is not None:
                        pad_info = f" (min_padding={float(obj['box_padding_px']):.1f}px < 3.0px)"
                    issues.append(
                        QAIssue(
                            code="text_overflows_box",
                            severity="error",
                            detail=(
                                f"Beat {beat_id} (t={t:.2f}s): badge '{label}' text touches or "
                                f"overflows its container box{pad_info}"
                            ),
                        )
                    )

            raw_cr = obj.get("contrast_ratio")
            if raw_cr is not None:
                cr = float(raw_cr)
                min_cr: float | None = None
                if kind in ("text", "badge"):
                    min_cr = MIN_TEXT_CONTRAST
                elif kind == "diagram":
                    min_cr = MIN_SHAPE_CONTRAST
                if min_cr is not None and cr < min_cr:
                    key = ("low_contrast", beat_id, label)
                    if key not in seen:
                        seen.add(key)
                        parts: list[str] = []
                        if obj.get("color_hex") is not None:
                            parts.append(f"color={obj['color_hex']}")
                        if obj.get("opacity") is not None:
                            parts.append(f"opacity={float(obj['opacity']):.2f}")
                        extra = f" ({', '.join(parts)})" if parts else ""
                        issues.append(
                            QAIssue(
                                code="low_contrast",
                                severity="error",
                                detail=(
                                    f"Beat {beat_id} (t={t:.2f}s): {kind} '{label}' has "
                                    f"contrast_ratio={cr:.2f} < {min_cr:.1f}{extra}"
                                ),
                            )
                        )

        for label, kind, x0, y0, x1, y1 in valid_objs:
            if x0 < margin or y0 < margin or x1 > w - margin or y1 > h - margin:
                key = ("edge_clipped", beat_id, label)
                if key not in seen:
                    seen.add(key)
                    issues.append(
                        QAIssue(
                            code="edge_clipped",
                            severity="error",
                            detail=(
                                f"Beat {beat_id} (t={t:.2f}s): {kind} '{label}' box "
                                f"[{x0:.1f}, {y0:.1f}, {x1:.1f}, {y1:.1f}] violates "
                                f"{margin:.0f}px margin on {width}x{height} frame"
                            ),
                        )
                    )

            if fmt == "short" and kind in ("text", "badge"):
                in_top = y0 < float(safe_zone.top)
                in_bottom = y1 > float(safe_zone.bottom)
                in_rail = x1 > float(safe_zone.right_rail_x) and y1 > float(safe_zone.right_rail_y)
                if in_top or in_bottom or in_rail:
                    key = ("mobile_danger_zone", beat_id, label)
                    if key not in seen:
                        seen.add(key)
                        reasons: list[str] = []
                        if in_top:
                            reasons.append(f"y0={y0:.1f}<top({safe_zone.top})")
                        if in_bottom:
                            reasons.append(f"y1={y1:.1f}>bottom({safe_zone.bottom})")
                        if in_rail:
                            reasons.append(
                                f"right_rail({x1:.1f}>{safe_zone.right_rail_x}, "
                                f"{y1:.1f}>{safe_zone.right_rail_y})"
                            )
                        issues.append(
                            QAIssue(
                                code="mobile_danger_zone",
                                severity="error",
                                detail=(
                                    f"Beat {beat_id} (t={t:.2f}s): Short {kind} '{label}' "
                                    f"enters mobile danger zone ({', '.join(reasons)})"
                                ),
                            )
                        )

        n_objs = len(valid_objs)
        for i in range(n_objs):
            label_a, kind_a, ax0, ay0, ax1, ay1 = valid_objs[i]
            for j in range(i + 1, n_objs):
                label_b, kind_b, bx0, by0, bx1, by1 = valid_objs[j]
                if kind_a not in ("text", "badge") and kind_b not in ("text", "badge"):
                    continue
                inter_w = min(ax1, bx1) - max(ax0, bx0)
                inter_h = min(ay1, by1) - max(ay0, by0)
                if inter_w > 6.0 and inter_h > 6.0:
                    min_area = min((ax1 - ax0) * (ay1 - ay0), (bx1 - bx0) * (by1 - by0))
                    ratio = (inter_w * inter_h) / max(min_area, 1.0)
                    if ratio >= 0.05:
                        pair_key = ("text_overlap", beat_id, tuple(sorted((label_a, label_b))))
                        if pair_key not in seen:
                            seen.add(pair_key)
                            issues.append(
                                QAIssue(
                                    code="text_overlap",
                                    severity="error",
                                    detail=(
                                        f"Beat {beat_id} (t={t:.2f}s): '{label_a}' ({kind_a}) "
                                        f"overlaps '{label_b}' ({kind_b}) by "
                                        f"{inter_w:.1f}x{inter_h:.1f}px ({ratio:.0%} of smaller box)"
                                    ),
                                )
                            )

    return issues


def _extract_frame_png(video_mp4: Path, timestamp_s: float, dest_png: Path) -> Path:
    t = max(0.0, float(timestamp_s))
    _run_cmd(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{t:.4f}",
            "-i",
            str(video_mp4),
            "-frames:v",
            "1",
            str(dest_png),
        ]
    )
    return dest_png


def _check_frame0_non_blank(video_mp4: Path) -> tuple[bool, float, float]:
    """Return (is_non_blank, brightness_std, foreground_fraction) for Frame 0."""
    with tempfile.TemporaryDirectory(prefix="studio_v3_f0_") as tmpdir:
        frame_path = Path(tmpdir) / "frame0.png"
        _extract_frame_png(video_mp4, 0.0, frame_path)
        if not frame_path.is_file():
            return False, 0.0, 0.0
        arr = np.asarray(Image.open(frame_path).convert("RGB"), dtype=np.float32)

    if arr.size == 0:
        return False, 0.0, 0.0

    luma = 0.2126 * arr[:, :, 0] + 0.7152 * arr[:, :, 1] + 0.0722 * arr[:, :, 2]
    std_val = float(np.std(luma))
    dist_obsidian = np.linalg.norm(arr - _OBSIDIAN_RGB[None, None, :], axis=2)
    dist_black = np.linalg.norm(arr, axis=2)
    min_bg_dist = np.minimum(dist_obsidian, dist_black)
    fg_frac = float(np.mean(min_bg_dist > 24.0))

    # Visible foreground content has either meaningful brightness variance or foreground pixels
    is_non_blank = (std_val >= 6.0 and fg_frac >= 0.001) or (fg_frac >= 0.004)
    return is_non_blank, std_val, fg_frac


def _format_ts(seconds: float) -> str:
    s = max(0.0, float(seconds))
    mins = int(s // 60)
    rem = s - mins * 60
    return f"{mins:02d}:{rem:05.2f}"


def build_contact_sheets(
    video_mp4: Path,
    beats_json: Path,
    review_dir: Path,
    cols: int = 3,
    rows: int = 3,
) -> list[Path]:
    """Sample beat start/mid frames and compose timestamped contact sheets."""
    video_path = Path(video_mp4)
    beats_path = Path(beats_json)
    out_dir = Path(review_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    meta = probe_media(video_path)
    duration_s = float(meta["duration"])
    vid_w = int(meta["width"]) or 1920
    vid_h = int(meta["height"]) or 1080
    max_ts = max(0.0, duration_s - 0.04)

    samples: list[tuple[str, float]] = []
    beats: list[dict[str, Any]] = []
    if beats_path.is_file():
        raw = json.loads(beats_path.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            beats = raw

    if beats:
        for b in beats:
            bid = str(b.get("id", "beat"))
            b_start = float(b.get("start", 0.0))
            b_end = float(b.get("end", b_start))
            t_start = min(max_ts, max(0.0, b_start + 0.03))
            t_mid = min(max_ts, max(0.0, 0.5 * (b_start + b_end)))
            samples.append((f"{bid} start", t_start))
            if abs(t_mid - t_start) > 0.08:
                samples.append((f"{bid} mid", t_mid))
    else:
        n_default = max(1, min(cols * rows, max(3, int(round(duration_s)))))
        for i in range(n_default):
            frac = i / max(1, n_default - 1) if n_default > 1 else 0.0
            samples.append((f"frame {i + 1}", frac * max_ts))

    if not samples:
        samples = [("t=0", 0.0)]

    # Tile dimensions preserving video aspect ratio
    if vid_w >= vid_h:
        tile_w = 480
        tile_h = max(120, int(round(tile_w * vid_h / max(1, vid_w))))
    else:
        tile_h = 480
        tile_w = max(120, int(round(tile_h * vid_w / max(1, vid_h))))

    pad = 12
    banner_h = 28
    per_sheet = max(1, cols * rows)
    font = ImageFont.load_default()
    sheet_paths: list[Path] = []

    with tempfile.TemporaryDirectory(prefix="studio_v3_sheets_") as tmpdir:
        tmp = Path(tmpdir)
        tiles: list[Image.Image] = []
        for idx, (label, ts) in enumerate(samples):
            frame_png = tmp / f"sample_{idx:04d}.png"
            _extract_frame_png(video_path, ts, frame_png)
            if frame_png.is_file():
                im = Image.open(frame_png).convert("RGB").resize((tile_w, tile_h), Image.Resampling.LANCZOS)
            else:
                im = Image.new("RGB", (tile_w, tile_h), (4, 7, 18))

            draw = ImageDraw.Draw(im)
            draw.rectangle([(0, 0), (tile_w, banner_h)], fill=(6, 10, 24))
            stamp = f"{label}  |  {_format_ts(ts)}"
            draw.text((8, 7), stamp, fill=(255, 209, 102), font=font)
            tiles.append(im)

        n_sheets = int(math.ceil(len(tiles) / per_sheet))
        for s_idx in range(n_sheets):
            batch = tiles[s_idx * per_sheet : (s_idx + 1) * per_sheet]
            actual_rows = min(rows, int(math.ceil(len(batch) / cols)))
            sheet_w = cols * tile_w + (cols + 1) * pad
            sheet_h = actual_rows * tile_h + (actual_rows + 1) * pad
            canvas = Image.new("RGB", (sheet_w, sheet_h), (10, 14, 26))

            for t_idx, tile in enumerate(batch):
                r = t_idx // cols
                c = t_idx % cols
                x = pad + c * (tile_w + pad)
                y = pad + r * (tile_h + pad)
                canvas.paste(tile, (x, y))

            sheet_path = out_dir / f"sheet_{s_idx + 1:02d}.png"
            canvas.save(sheet_path)
            sheet_paths.append(sheet_path)

    return sheet_paths


def run_qa(
    video_mp4: Path,
    audio_wav: Path,
    motion_log: Path,
    beats_json: Path,
    fmt: str,
    cfg: StudioConfig,
    review_dir: Path,
    *,
    expected_width: int | None = None,
    expected_height: int | None = None,
    expected_fps: int | None = None,
) -> QAReport:
    """Run all automated video/audio/cadence QA checks and generate contact sheets."""
    spec = cfg.format_spec(fmt)
    exp_w = int(expected_width) if expected_width is not None else int(spec.width)
    exp_h = int(expected_height) if expected_height is not None else int(spec.height)
    exp_fps = int(expected_fps) if expected_fps is not None else int(spec.fps)
    exp_fps_str = f"{exp_fps}/1"

    video_path = Path(video_mp4)
    audio_path = Path(audio_wav)
    motion_path = Path(motion_log)
    beats_path = Path(beats_json)
    out_review = Path(review_dir)
    out_review.mkdir(parents=True, exist_ok=True)

    issues: list[QAIssue] = []

    v_meta = probe_media(video_path)
    width = int(v_meta["width"])
    height = int(v_meta["height"])
    fps_str = str(v_meta["r_frame_rate"])
    video_dur = float(v_meta["video_duration"] or v_meta["duration"])

    if width != exp_w or height != exp_h:
        issues.append(
            QAIssue(
                code="resolution_mismatch",
                severity="error",
                detail=f"Expected {exp_w}x{exp_h}, got {width}x{height}",
            )
        )

    if fps_str != exp_fps_str:
        issues.append(
            QAIssue(
                code="fps_mismatch",
                severity="error",
                detail=f"Expected r_frame_rate={exp_fps_str}, got {fps_str}",
            )
        )

    audio_dur = 0.0
    if audio_path.is_file():
        a_meta = probe_media(audio_path)
        audio_dur = float(a_meta["duration"])
    elif v_meta.get("audio_duration", 0.0) > 0.0:
        audio_dur = float(v_meta["audio_duration"])

    av_drift_ms = abs(video_dur - audio_dur) * 1000.0 if audio_dur > 0.0 else 0.0
    if audio_dur > 0.0 and av_drift_ms >= 20.0:
        issues.append(
            QAIssue(
                code="av_drift",
                severity="error",
                detail=(
                    f"A/V drift {av_drift_ms:.1f} ms >= 20.0 ms "
                    f"(video={video_dur:.4f}s, audio={audio_dur:.4f}s)"
                ),
            )
        )

    frame0_ok, f0_std, f0_fg = _check_frame0_non_blank(video_path)
    if fmt == "short" and not frame0_ok:
        issues.append(
            QAIssue(
                code="frame0_blank",
                severity="error",
                detail=f"Short Frame 0 appears blank (luma_std={f0_std:.2f}, fg_frac={f0_fg:.4f})",
            )
        )

    motion_entries: list[dict[str, Any]] = []
    if motion_path.is_file():
        raw_motion = json.loads(motion_path.read_text(encoding="utf-8"))
        if isinstance(raw_motion, list):
            motion_entries = raw_motion
    issues.extend(check_static_holds(motion_entries, video_dur, spec.max_static_hold_s))

    geom_path = motion_path.parent / "geometry_log.json"
    if geom_path.is_file():
        raw_geom = json.loads(geom_path.read_text(encoding="utf-8"))
        if isinstance(raw_geom, list):
            issues.extend(
                check_geometry_layout(
                    raw_geom,
                    int(spec.width),
                    int(spec.height),
                    fmt,
                    cfg.safe_zone,
                )
            )

    sheets = build_contact_sheets(video_path, beats_path, out_review)

    passed = not any(i.severity == "error" for i in issues)
    report = QAReport(
        passed=passed,
        width=width,
        height=height,
        fps=fps_str,
        video_duration_s=video_dur,
        audio_duration_s=audio_dur,
        av_drift_ms=av_drift_ms,
        frame0_non_blank=frame0_ok,
        issues=issues,
        sheets=[str(p) for p in sheets],
    )
    (out_review / "qa_report.json").write_text(
        json.dumps(report.to_dict(), indent=2),
        encoding="utf-8",
    )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Studio v3 automated QA checks.")
    parser.add_argument("--project", required=True, type=Path, help="Project format directory containing out/ and audio/")
    parser.add_argument("--format", dest="fmt", required=True, choices=["short", "long"])
    parser.add_argument("--config", type=Path, default=None, help="Optional path to studio_config.yaml")
    args = parser.parse_args(argv)

    cfg = load_config(args.config)
    proj = args.project.resolve()
    out_dir = proj / "out"
    audio_dir = proj / "audio"

    video_mp4 = out_dir / "video.mp4"
    audio_wav = out_dir / "audio_master.wav"
    if not audio_wav.is_file():
        audio_wav = audio_dir / "narration_voice.wav"
    motion_log = out_dir / "motion_log.json"
    beats_json = audio_dir / "beats.json"
    review_dir = out_dir / "review"

    report = run_qa(video_mp4, audio_wav, motion_log, beats_json, args.fmt, cfg, review_dir)
    print(json.dumps(report.to_dict(), indent=2))
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
