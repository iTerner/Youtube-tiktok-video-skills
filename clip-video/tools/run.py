import argparse
import json
import os
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from tools.cut import cut_segments_with_fallback, cut_window_with_fallback, parse_segments
from tools.edit import export_vertical
from tools.ingest import download_audio, download_proxy, fetch_metadata, fetch_optional_signals
from tools.naming import next_output_dir
from tools.package import add_to_hub, cleanup_work, publish_analysis, write_zero_clip_run
from tools.paths import ensure_runtime_dirs, work_root
from tools.scan import run_scan, transcribe_source
from tools.validate import ClipStop
from tools.ytdlp import resolve_cookies_path


def _audio_then_speech(url: str, work_dir: Path) -> None:
    download_audio(url, work_dir / "audio.m4a")
    transcribe_source(work_dir)


def prepare_run(url: str, override: str | None = None) -> dict:
    ensure_runtime_dirs()
    meta = fetch_metadata(url)
    duration = float(meta.get("duration") or 0)
    output_dir = next_output_dir(str(meta.get("channel") or meta.get("uploader") or "channel"), str(meta.get("title") or "video"), override=override)
    work_dir = work_root() / uuid.uuid4().hex[:10]
    work_dir.mkdir(parents=True, exist_ok=True)
    (work_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    if duration and duration < 30:
        write_zero_clip_run(output_dir, "Source is under 30 seconds.")
        cleanup_work(work_dir)
        return {"work_dir": work_dir, "output_dir": output_dir, "meta": meta, "zero": True}
    # Independent downloads: YouTube limits the speed of each one, not the sum.
    with ThreadPoolExecutor() as pool:
        jobs = [
            pool.submit(_audio_then_speech, url, work_dir),
            pool.submit(download_proxy, url, work_dir / "proxy.mp4"),
            pool.submit(fetch_optional_signals, url, work_dir),
        ]
    for job in jobs:
        job.result()
    return {"work_dir": work_dir, "output_dir": output_dir, "meta": meta, "zero": False}


def main() -> None:
    # An agent reads the output through a pipe. Windows then uses an old code page that
    # stops at a Hebrew folder name or an emoji.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--folder")
    parser.add_argument(
        "--stage",
        required=True,
        choices=["ingest", "scan", "cut", "edit", "package", "start", "finish-keep", "finish"],
    )
    parser.add_argument("--work")
    parser.add_argument("--output")
    parser.add_argument("--start", type=float)
    parser.add_argument("--end", type=float)
    parser.add_argument(
        "--segments",
        default="",
        help="Optional multi-segment spec ('s1-e1,s2-e2' or JSON [[s1,e1],[s2,e2]]) to cut out mid-clip interruptions.",
    )
    parser.add_argument("--index", type=int, default=1)
    parser.add_argument("--layout", default="")
    parser.add_argument("--title", default="")
    parser.add_argument(
        "--hook-title",
        default="",
        help="Optional viral timed hook banner shown for the first few seconds (supports color emojis).",
    )
    parser.add_argument(
        "--hook-duration",
        type=float,
        default=5.0,
        help="Duration in seconds for --hook-title (default: 5.0).",
    )
    parser.add_argument(
        "--hook-style",
        choices=["absurd", "classic"],
        default="absurd",
        help="Typography style for --hook-title: 'absurd' (mixed-scale + crimson emphasis + tilt, default) or 'classic'.",
    )
    parser.add_argument("--cover-words", default="")
    parser.add_argument("--copy-json")
    parser.add_argument("--captions-json")
    parser.add_argument(
        "--red-phrases",
        default="",
        help="Optional top 2-3 viral sub-sentences for inline red captions (JSON array or '|'-separated string).",
    )
    parser.add_argument("--kept-count", type=int, default=None)
    parser.add_argument("--reason")
    parser.add_argument("--hub", help="With --stage finish: folder that gets one subfolder per kept clip.")
    parser.add_argument("--cookies", help="Optional path to Netscape cookies.txt for yt-dlp.")
    args = parser.parse_args()
    started = time.perf_counter()
    try:
        _run(args)
    finally:
        elapsed = time.perf_counter() - started
        print(f"runtime: {elapsed:.1f}s", file=sys.stderr)


def _run(args) -> None:
    from tools.pipeline import finish_keep, finish_run, start_run

    def _json_arg(value, default):
        if not value:
            return default
        if value.lstrip()[:1] in ("{", "["):
            return json.loads(value)
        # utf-8-sig: PowerShell writes a byte order mark at the start of the file.
        return json.loads(Path(value).read_text(encoding="utf-8-sig"))

    def _parse_red_phrases(raw: str) -> list[str]:
        text = str(raw or "").strip()
        if not text:
            return []
        if text.startswith("["):
            try:
                parsed = json.loads(text)
                if isinstance(parsed, list):
                    return [str(item).strip() for item in parsed if str(item).strip()][:3]
            except Exception:
                pass
        sep = "|" if "|" in text else (";" if ";" in text else None)
        if sep:
            return [part.strip() for part in text.split(sep) if part.strip()][:3]
        return [text]

    def _public_result(result: dict) -> dict:
        return {k: str(v) if isinstance(v, Path) else v for k, v in result.items() if k != "meta"}

    try:
        if args.cookies:
            resolved_cookies = resolve_cookies_path(args.cookies)
            if resolved_cookies is not None:
                os.environ["YTDLP_COOKIES"] = str(resolved_cookies)
        if args.stage == "ingest":
            result = prepare_run(args.url, override=args.folder)
            print(json.dumps(_public_result(result)))
            return
        if args.stage == "start":
            result = start_run(args.url, override=args.folder)
            print(json.dumps(_public_result(result)))
            return
        work_dir = Path(args.work)
        output_dir = Path(args.output)
        if args.stage == "scan":
            print(run_scan(work_dir))
        elif args.stage == "cut":
            dest = work_dir / f"window_{args.index:02d}.mp4"
            if args.segments:
                print(cut_segments_with_fallback(args.url, parse_segments(args.segments), dest, work_dir))
            else:
                print(cut_window_with_fallback(args.url, args.start, args.end, dest, work_dir))
        elif args.stage == "edit":
            src = work_dir / f"window_{args.index:02d}.mp4"
            dest = output_dir / f"clip_{args.index:02d}.mp4"
            print(
                export_vertical(
                    src,
                    dest,
                    args.layout,
                    args.title,
                    [],
                    hook_title=args.hook_title,
                    hook_duration=args.hook_duration,
                    hook_style=args.hook_style,
                    red_phrases=_parse_red_phrases(args.red_phrases) or None,
                )
            )
        elif args.stage == "package":
            publish_analysis(work_dir, output_dir)
            cleanup_work(work_dir)
            print(output_dir)
        elif args.stage == "finish-keep":
            result = finish_keep(
                work_dir,
                output_dir,
                args.url,
                args.index,
                args.start,
                args.end,
                args.layout,
                args.title,
                _json_arg(args.copy_json, {}),
                args.cover_words,
                _json_arg(args.captions_json, []),
                segments=args.segments or None,
                hook_title=args.hook_title,
                hook_duration=args.hook_duration,
                hook_style=args.hook_style,
                red_phrases=_parse_red_phrases(args.red_phrases) or None,
            )
            for warning in result.get("copy_warnings") or []:
                print(f"viral copy warning: {warning}", file=sys.stderr)
            for warning in result.get("coherence_warnings") or []:
                print(f"segment coherence warning: {warning}", file=sys.stderr)
            for warning in result.get("framing_warnings") or []:
                print(f"framing warning: {warning}", file=sys.stderr)
            print(json.dumps(_public_result(result)))
        elif args.stage == "finish":
            if args.kept_count is None:
                raise SystemExit("Pass --kept-count.")
            print(finish_run(work_dir, output_dir, kept_count=args.kept_count, reason=args.reason))
            if args.hub:
                for folder in add_to_hub(output_dir, Path(args.hub)):
                    print(folder)
    except ClipStop as exc:
        raise SystemExit(exc.message)
    except ValueError as exc:
        raise SystemExit(str(exc))


if __name__ == "__main__":
    main()
