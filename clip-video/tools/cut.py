import json
import subprocess
import sys
from pathlib import Path

from tools.validate import ClipStop
from tools.ytdlp import build_ytdlp_cmd, run_ytdlp

SECTION_ATTEMPTS = 3
# YouTube's VP9 has the most detail at 1080p60. H.264 and AV1 are visibly softer there.
# "proto" takes the direct file: the same picture as a stream list can take 10 times longer.
BEST_SOURCE = ("-S", "res:1080,fps:60,vcodec:vp9,proto", "-f", "bv*+ba/b")
# A window is working media: the export compresses it once more. So keep almost all
# detail here, and spend no time on a small file.
WINDOW_CODEC = (
    "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k",
)


def _default_runner(args, dest=None):
    return run_ytdlp(args, dest=dest)


def _ytdlp(*parts):
    return build_ytdlp_cmd(*parts)


def resolve_download(dest: Path) -> Path:
    dest = Path(dest)
    if dest.exists():
        return dest
    matches = sorted(dest.parent.glob(dest.name + "*")) + sorted(dest.parent.glob(dest.stem + ".*"))
    for match in matches:
        if match.is_file():
            return match
    raise FileNotFoundError(dest)


def _normalize(actual: Path, dest: Path) -> Path:
    actual = Path(actual)
    dest = Path(dest)
    if actual.resolve() != dest.resolve():
        dest.write_bytes(actual.read_bytes())
    return dest


def _ffprobe_json(path: Path) -> dict:
    raw = subprocess.check_output(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration:stream=codec_type,start_time,duration",
            "-of", "json", str(path),
        ],
        text=True,
        stderr=subprocess.DEVNULL,
    )
    return json.loads(raw)


def _packet_times(path: Path, stream: str) -> list[float]:
    raw = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-select_streams", stream,
            "-show_entries", "packet=pts_time", "-of", "csv=p=0", str(path),
        ],
        text=True,
        stderr=subprocess.DEVNULL,
    )
    times = []
    for line in raw.splitlines():
        token = line.strip().split(",")[0]
        if not token:
            continue
        try:
            times.append(float(token))
        except ValueError:
            continue
    return times


def window_is_usable(path: Path, start: float, end: float) -> bool:
    path = Path(path)
    if not path.exists() or path.stat().st_size < 1000:
        return False
    requested = max(0.0, float(end) - float(start))
    try:
        info = _ffprobe_json(path)
        video_times = _packet_times(path, "v:0")
        audio_times = _packet_times(path, "a:0")
    except Exception:
        return False
    streams = info.get("streams") or []
    has_video = any(item.get("codec_type") == "video" for item in streams)
    has_audio = any(item.get("codec_type") == "audio" for item in streams)
    if not has_video or not has_audio or not video_times or not audio_times:
        return False
    if video_times[0] > 0.5:
        return False
    duration = float((info.get("format") or {}).get("duration") or 0.0)
    if requested and abs(duration - requested) > 2.0:
        return False
    if requested and audio_times[-1] < requested - 1.5:
        return False
    return True


def _cut_high_res(high: Path, start: float, end: float, dest: Path) -> None:
    subprocess.check_call(
        [
            "ffmpeg", "-y", "-ss", str(start), "-to", str(end), "-i", str(high),
            *WINDOW_CODEC, str(dest),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def download_window(url: str, start: float, end: float, dest: Path, runner=None) -> Path:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    runner = runner or _default_runner
    runner(
        _ytdlp(
            "--download-sections",
            f"*{start}-{end}",
            # Without this the cut starts at the keyframe before, and every caption is late.
            "--force-keyframes-at-cuts",
            "--downloader-args", f"ffmpeg_o:{' '.join(WINDOW_CODEC)}",
            *BEST_SOURCE,
            "--merge-output-format",
            "mp4",
            "-o",
            str(dest),
            url,
        ),
        dest=dest,
    )
    actual = resolve_download(dest)
    return _normalize(actual, dest)


def cut_window_with_fallback(url: str, start: float, end: float, dest: Path, work_dir: Path, runner=None) -> Path:
    dest = Path(dest)
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    runner = runner or _default_runner
    # YouTube drops a section download now and then. A retry takes seconds, and the
    # fallback below downloads the full source.
    for _ in range(SECTION_ATTEMPTS):
        try:
            download_window(url, start, end, dest, runner=runner)
            if window_is_usable(dest, start, end):
                return dest
        except ClipStop:
            raise
        except Exception as exc:
            print(f"cut warning: section download failed ({exc})", file=sys.stderr)
        for leftover in dest.parent.glob(dest.stem + ".*"):
            leftover.unlink()
    high = work_dir / "source_high.mp4"
    try:
        runner(
            _ytdlp(*BEST_SOURCE, "-o", str(high), url),
            dest=high,
        )
        high = _normalize(resolve_download(high), high)
        _cut_high_res(high, start, end, dest)
    except ClipStop:
        raise
    except Exception:
        pass
    if not dest.exists():
        try:
            actual = resolve_download(dest)
            _normalize(actual, dest)
        except FileNotFoundError:
            pass
    if (not dest.exists()) or dest.stat().st_size < 1000:
        if dest.exists():
            dest.unlink()
        raise RuntimeError("High-res window cut failed.")
    return dest


def _parse_timestamp(value) -> float:
    """Parse seconds as float or 'MM:SS(.ms)' / 'HH:MM:SS(.ms)' timestamp string."""
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value or "").strip()
    if not text:
        raise ValueError("Timestamp cannot be empty.")
    if ":" not in text:
        return float(text)
    parts = text.split(":")
    if len(parts) == 2:
        mins, secs = parts
        m_val, s_val = float(mins), float(secs)
        if m_val < 0 or s_val < 0 or s_val >= 60:
            raise ValueError(f"Invalid MM:SS timestamp: '{text}'")
        return m_val * 60.0 + s_val
    if len(parts) == 3:
        hrs, mins, secs = parts
        h_val, m_val, s_val = float(hrs), float(mins), float(secs)
        if h_val < 0 or m_val < 0 or m_val >= 60 or s_val < 0 or s_val >= 60:
            raise ValueError(f"Invalid HH:MM:SS timestamp: '{text}'")
        return h_val * 3600.0 + m_val * 60.0 + s_val
    raise ValueError(f"Invalid timestamp: '{text}'")


def parse_segments(raw) -> list[tuple[float, float]]:
    """Parse segment specs from CLI string ('s1-e1,s2-e2' or 'MM:SS-MM:SS,...') or JSON list into sorted (start, end) tuples."""
    if raw is None or raw == "":
        return []
    items = raw
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return []
        if text.startswith("["):
            items = json.loads(text)
        else:
            parsed: list[tuple[float, float]] = []
            for part in text.split(","):
                token = part.strip()
                if not token:
                    continue
                if "-" not in token:
                    raise ValueError(f"Invalid segment '{token}'. Expected 'start-end'.")
                left, right = token.split("-", 1)
                parsed.append((_parse_timestamp(left), _parse_timestamp(right)))
            items = parsed
    segments: list[tuple[float, float]] = []
    if not isinstance(items, (list, tuple)):
        raise ValueError("Segments must be a list of [start, end] pairs or 's1-e1,s2-e2' string.")
    for item in items:
        if isinstance(item, dict):
            start = _parse_timestamp(item["start"])
            end = _parse_timestamp(item["end"])
        elif isinstance(item, (list, tuple)) and len(item) == 2:
            start = _parse_timestamp(item[0])
            end = _parse_timestamp(item[1])
        else:
            raise ValueError(f"Invalid segment entry: {item!r}")
        if start < 0.0 or end <= start:
            raise ValueError(f"Segment must satisfy 0 <= start < end, got ({start}, {end}).")
        segments.append((start, end))
    if not segments:
        raise ValueError("Segments list cannot be empty.")
    for prev, curr in zip(segments, segments[1:]):
        if curr[0] < prev[1]:
            raise ValueError(
                f"Segments must be sorted and non-overlapping, got {prev} followed by {curr}."
            )
    return segments


def concat_segments(
    src: Path,
    segments: list[tuple[float, float]],
    dest: Path,
    base_offset: float = 0.0,
) -> Path:
    """Trim and concatenate multiple (start, end) segments from a single media file cleanly."""
    src = Path(src)
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not segments:
        raise ValueError("segments cannot be empty.")
    filter_parts: list[str] = []
    concat_inputs: list[str] = []
    for idx, (seg_start, seg_end) in enumerate(segments):
        rel_start = max(0.0, float(seg_start) - float(base_offset))
        rel_end = max(rel_start + 0.05, float(seg_end) - float(base_offset))
        filter_parts.append(
            f"[0:v]trim=start={rel_start:.3f}:end={rel_end:.3f},setpts=PTS-STARTPTS[v{idx}]"
        )
        filter_parts.append(
            f"[0:a]atrim=start={rel_start:.3f}:end={rel_end:.3f},asetpts=PTS-STARTPTS[a{idx}]"
        )
        concat_inputs.append(f"[v{idx}][a{idx}]")
    n = len(segments)
    filter_complex = (
        ";".join(filter_parts)
        + ";"
        + "".join(concat_inputs)
        + f"concat=n={n}:v=1:a=1[joined][outa];[joined]fps={_frame_rate(src)}[outv]"
    )
    subprocess.check_call(
        [
            "ffmpeg", "-y", "-i", str(src),
            "-filter_complex", filter_complex,
            "-map", "[outv]", "-map", "[outa]",
            *WINDOW_CODEC, str(dest),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return dest


def _frame_rate(path: Path) -> str:
    """Frame rate such as "60/1". setpts drops it from ffmpeg 7 on, and a join without
    it is labeled 25 fps: the framing then follows an editor zoom some frames late."""
    return subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate",
            "-of", "csv=p=0", str(path),
        ],
        text=True,
    ).strip().split(",")[0]


def _probe_video_dims(path: Path) -> tuple[int, int]:
    raw = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height",
            "-of", "csv=p=0", str(path),
        ],
        text=True,
        stderr=subprocess.DEVNULL,
    )
    w, h = raw.strip().split(",")[:2]
    return int(w), int(h)


def _concat_segment_files(files: list[Path], dest: Path) -> Path:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not files:
        raise ValueError("files cannot be empty.")
    target_w, target_h = _probe_video_dims(files[0])
    cmd = ["ffmpeg", "-y"]
    concat_inputs: list[str] = []
    filter_parts: list[str] = []
    for idx, path in enumerate(files):
        cmd.extend(["-i", str(path)])
        filter_parts.append(
            f"[{idx}:v]scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
            f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2,setsar=1,setpts=PTS-STARTPTS[v{idx}]"
        )
        filter_parts.append(
            f"[{idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,asetpts=PTS-STARTPTS[a{idx}]"
        )
        concat_inputs.append(f"[v{idx}][a{idx}]")
    filter_complex = (
        ";".join(filter_parts)
        + ";"
        + "".join(concat_inputs)
        + f"concat=n={len(files)}:v=1:a=1[joined][outa];[joined]fps={_frame_rate(files[0])}[outv]"
    )
    cmd.extend([
        "-filter_complex", filter_complex,
        "-map", "[outv]", "-map", "[outa]",
        *WINDOW_CODEC, str(dest),
    ])
    subprocess.check_call(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return dest


def cut_segments_with_fallback(
    url: str,
    segments: list[tuple[float, float]],
    dest: Path,
    work_dir: Path,
    runner=None,
) -> Path:
    """Cut one or multiple source segments and concatenate them into a single clean window file."""
    parsed = parse_segments(segments)
    dest = Path(dest)
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    if len(parsed) == 1:
        start, end = parsed[0]
        return cut_window_with_fallback(url, start, end, dest, work_dir, runner=runner)

    span_start = parsed[0][0]
    span_end = parsed[-1][1]
    if (span_end - span_start) <= 300.0:
        span_file = work_dir / f"{dest.stem}_span.mp4"
        cut_window_with_fallback(url, span_start, span_end, span_file, work_dir, runner=runner)
        return concat_segments(span_file, parsed, dest, base_offset=span_start)

    part_files: list[Path] = []
    for idx, (seg_start, seg_end) in enumerate(parsed):
        part = work_dir / f"{dest.stem}_seg_{idx:02d}.mp4"
        cut_window_with_fallback(url, seg_start, seg_end, part, work_dir, runner=runner)
        part_files.append(part)
    return _concat_segment_files(part_files, dest)
