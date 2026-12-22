"""High-CPM A/B packaging, YouTube chapters, multi-line .docx captions, and Zernio upload bundle builder."""

from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from types import ModuleType

_CAPTIONS_DOCX_CANDIDATES = (
    Path(__file__).resolve().parents[1] / "scripts" / "build_captions_docx.py",
    Path.home() / ".agents" / "skills" / "science-ai-explainer-videos" / "scripts" / "build_captions_docx.py",
    Path.home() / ".agents" / "skills" / "3b1b-pair-studio" / "scripts" / "build_captions_docx.py",
)

_CACHED_DOCX_MODULE: ModuleType | None = None


def _load_captions_docx_module() -> ModuleType:
    """Dynamically load the shared OOXML .docx builder with multi-line <w:br/> chapter preservation."""
    global _CACHED_DOCX_MODULE
    if _CACHED_DOCX_MODULE is not None:
        return _CACHED_DOCX_MODULE
    for candidate in _CAPTIONS_DOCX_CANDIDATES:
        if candidate.is_file():
            spec = importlib.util.spec_from_file_location("_studio_v3_build_captions_docx", candidate)
            if spec is None or spec.loader is None:
                continue
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _CACHED_DOCX_MODULE = mod
            return mod
    raise FileNotFoundError(
        "Could not locate 3b1b-pair-studio/scripts/build_captions_docx.py in expected skill paths."
    )


def _fmt_chapter_ts(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours:d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def build_youtube_chapters(beats_json: Path) -> str:
    """Generate YouTube interactive chapter lines (``00:00 ...``) from ``beats.json``.

    Respects YouTube's rules:
      - First chapter starts at ``00:00``.
      - Consecutive chapters are spaced by at least ``10.0 s``.
      - Returns an empty string if fewer than ``3`` distinct chapters qualify.
    """
    raw = json.loads(Path(beats_json).read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        beats = raw.get("beats") or []
    elif isinstance(raw, list):
        beats = raw
    else:
        return ""

    if not beats:
        return ""

    chapters: list[tuple[float, str]] = []
    seen_labels: set[str] = set()
    for idx, beat in enumerate(beats):
        if not isinstance(beat, dict):
            continue
        raw_label = (
            str(beat.get("unit_title") or "").strip()
            or str(beat.get("title") or "").strip()
            or str(beat.get("unit_id") or "").strip().replace("_", " ").title()
            or str(beat.get("id") or "").strip().replace("_", " ").title()
        )
        label = " ".join(raw_label.split())
        if not label or label in seen_labels:
            continue
        start = 0.0 if not chapters and idx == 0 else float(beat.get("start", 0.0))
        if not chapters:
            start = 0.0
        elif (start - chapters[-1][0]) < 10.0:
            continue
        seen_labels.add(label)
        chapters.append((start, label))

    if len(chapters) < 3:
        return ""
    return "\n".join(f"{_fmt_chapter_ts(ts)} {title}" for ts, title in chapters)


def probe_video(mp4: Path) -> dict:
    """Return format and video/audio stream properties via ffprobe."""
    done = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(mp4)],
        capture_output=True,
        text=True,
        check=True,
    )
    info = json.loads(done.stdout)
    video = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), {})
    audio = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), {})
    return {
        "duration": float(info["format"]["duration"]),
        "width": int(video.get("width", 0)),
        "height": int(video.get("height", 0)),
        "fps": video.get("r_frame_rate"),
        "audio_codec": audio.get("codec_name"),
        "sample_rate": int(audio.get("sample_rate", 0)),
        "channels": int(audio.get("channels", 0)),
    }


def _validate_streams(short_mp4: Path, long_mp4: Path) -> tuple[dict, dict]:
    sp = probe_video(short_mp4)
    lp = probe_video(long_mp4)
    if sp["width"] != 1080 or sp["height"] != 1920 or sp["fps"] != "60/1":
        raise ValueError(f"Short video must be 1080x1920 @ 60/1 FPS, got {sp}")
    if sp["duration"] < 60.0:
        raise ValueError(f"Short video must be >= 60.0 s, got {sp['duration']:.2f} s")
    if lp["width"] != 1920 or lp["height"] != 1080 or lp["fps"] != "60/1":
        raise ValueError(f"Long video must be 1920x1080 @ 60/1 FPS, got {lp}")
    if not (240.0 <= lp["duration"] <= 1500.0):
        raise ValueError(f"Long video must be 240.0..1500.0 s (4-25 min), got {lp['duration']:.2f} s")
    return sp, lp


def _format_platform_copy(
    slug: str,
    captions: dict,
    chapters: str,
    long_meta_data: dict | None,
) -> str:
    long_c = captions.get("long") or {}
    short_c = captions.get("short") or {}
    lines = [
        f"=== {slug} ===",
        "",
        "[YouTube Long — Variant A]",
        f"Title A: {long_c.get('title', '').strip()}",
    ]
    title_b = str(long_c.get("title_b") or (captions.get("variant_b") or {}).get("long_title") or "").strip()
    if title_b:
        lines.append(f"Title B: {title_b}")
    lines.extend([
        "",
        "Description:",
        str(long_c.get("description", "")).strip(),
    ])
    if chapters.strip():
        lines.extend(["", "Chapters:", chapters.strip()])
    if long_meta_data:
        tags = long_meta_data.get("tags") or []
        first_comment = long_meta_data.get("first_comment") or long_meta_data.get("firstComment") or ""
        if tags:
            lines.extend(["", f"Tags: {', '.join(str(t) for t in tags)}"])
        if first_comment:
            lines.extend(["", f"First Comment: {first_comment}"])
    lines.extend([
        "",
        "[TikTok / YouTube Shorts]",
        f"TikTok Title: {short_c.get('tiktok_title', '').strip()}",
        f"YouTube Shorts Title: {short_c.get('youtube_shorts_title', '').strip()}",
        f"YouTube Shorts Description: {short_c.get('youtube_shorts_description', '').strip()}",
        "",
    ])
    return "\n".join(lines)


def package_v3_pair(
    base_dir: Path,
    slug: str,
    short_mp4: Path,
    long_mp4: Path,
    captions_json: Path,
    *,
    long_beats_json: Path | None = None,
    short_cover: Path | None = None,
    long_thumb: Path | None = None,
    variant_b_thumb: Path | None = None,
    variant_b_cover: Path | None = None,
    long_meta: Path | None = None,
    stamp: str | None = None,
    label: str = "single video",
    accounts_shorts: str = "chat.ai",
    accounts_long: str = "chat.ai",
    validate_streams: bool = True,
) -> dict:
    """Package a paired 3b1b v3 Short + Long topic into a Zernio-ready dated upload bundle."""
    folder_stamp = stamp or datetime.now().strftime("%Y-%m-%d_%H-%M")
    clean_label = label.strip() or "single video"
    root = Path(base_dir) / f"{folder_stamp}_{clean_label}"
    shorts_dir = root / "shorts"
    long_dir = root / "long_videos"
    pub_dir = root / "publishing"
    shorts_dir.mkdir(parents=True, exist_ok=True)
    long_dir.mkdir(parents=True, exist_ok=True)
    pub_dir.mkdir(parents=True, exist_ok=True)

    dst_short_mp4 = shorts_dir / f"{slug}.mp4"
    dst_long_mp4 = long_dir / f"{slug}.mp4"
    shutil.copy2(short_mp4, dst_short_mp4)
    shutil.copy2(long_mp4, dst_long_mp4)

    short_probe: dict | None = None
    long_probe: dict | None = None
    if validate_streams:
        short_probe, long_probe = _validate_streams(dst_short_mp4, dst_long_mp4)

    captions = json.loads(Path(captions_json).read_text(encoding="utf-8"))
    chapters = ""
    if long_beats_json is not None and Path(long_beats_json).is_file():
        chapters = build_youtube_chapters(Path(long_beats_json))

    docx_mod = _load_captions_docx_module()
    dst_long_docx = long_dir / f"{slug}.docx"
    dst_short_docx = shorts_dir / f"{slug}.docx"
    docx_mod.build_long_docx(
        dst_long_docx,
        captions["long"]["title"],
        captions["long"]["description"],
        chapters=chapters,
    )
    docx_mod.build_short_docx(
        dst_short_docx,
        captions["short"]["tiktok_title"],
        captions["short"]["youtube_shorts_title"],
        captions["short"]["youtube_shorts_description"],
    )

    extras: dict[str, str] = {}
    if short_cover is not None and Path(short_cover).is_file():
        dst = shorts_dir / f"{slug}_cover{Path(short_cover).suffix.lower()}"
        shutil.copy2(short_cover, dst)
        extras["short_cover"] = str(dst)

    if long_thumb is not None and Path(long_thumb).is_file():
        dst = long_dir / f"{slug}_thumb{Path(long_thumb).suffix.lower()}"
        shutil.copy2(long_thumb, dst)
        extras["long_thumb"] = str(dst)

    long_meta_data: dict | None = None
    if long_meta is not None and Path(long_meta).is_file():
        dst = long_dir / f"{slug}.meta.json"
        shutil.copy2(long_meta, dst)
        extras["long_meta"] = str(dst)
        long_meta_data = json.loads(Path(long_meta).read_text(encoding="utf-8"))

    if variant_b_thumb is not None and Path(variant_b_thumb).is_file():
        dst = pub_dir / f"{slug}_thumb_B{Path(variant_b_thumb).suffix.lower()}"
        shutil.copy2(variant_b_thumb, dst)
        extras["variant_b_thumb"] = str(dst)

    if variant_b_cover is not None and Path(variant_b_cover).is_file():
        dst = pub_dir / f"{slug}_cover_B{Path(variant_b_cover).suffix.lower()}"
        shutil.copy2(variant_b_cover, dst)
        extras["variant_b_cover"] = str(dst)

    platform_copy_path = pub_dir / "platform_copy.txt"
    copy_block = _format_platform_copy(slug, captions, chapters, long_meta_data)
    if platform_copy_path.is_file():
        existing = platform_copy_path.read_text(encoding="utf-8")
        if f"=== {slug} ===" not in existing:
            platform_copy_path.write_text(existing.rstrip() + "\n\n" + copy_block, encoding="utf-8")
        else:
            platform_copy_path.write_text(copy_block, encoding="utf-8")
    else:
        platform_copy_path.write_text(copy_block, encoding="utf-8")

    short_pairs = sum(1 for p in shorts_dir.glob("*.mp4") if (shorts_dir / f"{p.stem}.docx").is_file())
    long_pairs = sum(1 for p in long_dir.glob("*.mp4") if (long_dir / f"{p.stem}.docx").is_file())
    upload_cli = (
        f'.\\.venv\\Scripts\\python.exe AI-video-content\\upload_videos.py '
        f'--folder "{root}" --accounts-shorts {accounts_shorts} --accounts-long {accounts_long}'
    )

    return {
        "root": str(root),
        "slug": slug,
        "shorts": {
            "mp4": str(dst_short_mp4),
            "docx": str(dst_short_docx),
            "cover": extras.get("short_cover"),
            "probe": short_probe,
        },
        "long_videos": {
            "mp4": str(dst_long_mp4),
            "docx": str(dst_long_docx),
            "thumb": extras.get("long_thumb"),
            "meta": extras.get("long_meta"),
            "chapters": chapters,
            "probe": long_probe,
        },
        "publishing": {
            "dir": str(pub_dir),
            "platform_copy": str(platform_copy_path),
            "variant_b_thumb": extras.get("variant_b_thumb"),
            "variant_b_cover": extras.get("variant_b_cover"),
        },
        "bundle_counts": {"shorts": short_pairs, "long_videos": long_pairs},
        "upload_cli": upload_cli,
    }


package_v3_bundle = package_v3_pair


def _discover_optional(project_dir: Path, candidates: tuple[str, ...]) -> Path | None:
    for rel in candidates:
        p = project_dir / rel
        if p.is_file():
            return p
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, required=True, help="Parent directory for dated upload bundle")
    parser.add_argument("--slug", required=True, help="Paired filename stem, e.g. 01_llm_superposition_polytopes")
    parser.add_argument(
        "--project",
        type=Path,
        default=None,
        help="Optional topic project directory to auto-discover short/long MP4s, beats.json, captions.json, thumbs & meta",
    )
    parser.add_argument("--short-mp4", type=Path, default=None)
    parser.add_argument("--long-mp4", type=Path, default=None)
    parser.add_argument("--captions-json", type=Path, default=None)
    parser.add_argument("--long-beats-json", type=Path, default=None)
    parser.add_argument("--short-cover", type=Path, default=None)
    parser.add_argument("--long-thumb", type=Path, default=None)
    parser.add_argument("--variant-b-thumb", type=Path, default=None)
    parser.add_argument("--variant-b-cover", type=Path, default=None)
    parser.add_argument("--long-meta", type=Path, default=None)
    parser.add_argument("--stamp", default=None, help="Shared YYYY-MM-DD_HH-MM prefix for multi-topic batches")
    parser.add_argument("--label", default="single video", help="Bundle suffix after stamp (default: 'single video')")
    parser.add_argument("--accounts-shorts", default="chat.ai")
    parser.add_argument("--accounts-long", default="chat.ai")
    parser.add_argument("--no-validate", action="store_true", help="Skip ffprobe stream validation")
    args = parser.parse_args(argv)

    proj = args.project
    short_mp4 = args.short_mp4 or (proj / "short" / "out" / "video.mp4" if proj else None)
    long_mp4 = args.long_mp4 or (proj / "long" / "out" / "video.mp4" if proj else None)
    captions_json = args.captions_json or (proj / "captions.json" if proj else None)
    if short_mp4 is None or long_mp4 is None or captions_json is None:
        raise SystemExit("Provide --project or explicit --short-mp4, --long-mp4, and --captions-json")

    long_beats_json = args.long_beats_json or (
        _discover_optional(proj, ("long/audio/beats.json", "long/plan/events.json")) if proj else None
    )
    short_cover = args.short_cover or (
        _discover_optional(proj, ("publishing/cover_A.png", "short/out/cover_A.png", "short/out/cover.png"))
        if proj
        else None
    )
    long_thumb = args.long_thumb or (
        _discover_optional(proj, ("publishing/thumb_A.png", "long/out/thumb_A.png", "long/out/thumb.png"))
        if proj
        else None
    )
    variant_b_thumb = args.variant_b_thumb or (
        _discover_optional(proj, ("publishing/thumb_B.png", "long/out/thumb_B.png")) if proj else None
    )
    variant_b_cover = args.variant_b_cover or (
        _discover_optional(proj, ("publishing/cover_B.png", "short/out/cover_B.png")) if proj else None
    )
    long_meta = args.long_meta or (_discover_optional(proj, ("long_meta.json", "long/meta.json")) if proj else None)

    summary = package_v3_pair(
        base_dir=args.base_dir,
        slug=args.slug,
        short_mp4=short_mp4,
        long_mp4=long_mp4,
        captions_json=captions_json,
        long_beats_json=long_beats_json,
        short_cover=short_cover,
        long_thumb=long_thumb,
        variant_b_thumb=variant_b_thumb,
        variant_b_cover=variant_b_cover,
        long_meta=long_meta,
        stamp=args.stamp,
        label=args.label,
        accounts_shorts=args.accounts_shorts,
        accounts_long=args.accounts_long,
        validate_streams=not args.no_validate,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
