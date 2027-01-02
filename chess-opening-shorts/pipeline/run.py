from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path
from chess_videos.v2.pipeline.mix import mix_audio
from chess_videos.v2.pipeline.package import extract_qa_sheet, mark_trap_used, write_post_files
from chess_videos.v2.pipeline.pick import DEFAULT_USED
from chess_videos.v2.pipeline.render import render_video
from chess_videos.v2.pipeline.script_schema import ScriptDoc
from chess_videos.v2.pipeline.timeline import audit_timeline_sync, compile_timeline
from chess_videos.v2.pipeline.tts import synthesize_narration
from chess_videos.v2.pipeline.verify import verify_script_moves

DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "output"


def run_video_pipeline(
    script_path: Path,
    out_root: Path = DEFAULT_OUTPUT,
    handle: str = "",
    mark_used: bool = True,
    allow_short: bool = False,
) -> Path:
    script = ScriptDoc(**json.loads(script_path.read_text(encoding="utf-8")))
    report = verify_script_moves(script)
    if not report.ok:
        raise RuntimeError(f"Script verification failed: {report.errors}")

    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M")
    out_dir = out_root / f"{stamp}_{script.trap_id}"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "script.json").write_text(script.model_dump_json(indent=2), encoding="utf-8")

    tts_data = synthesize_narration(script, out_dir)
    if not allow_short and float(tts_data["duration"]) < 56.5:
        raise RuntimeError(
            f"Narration is only {tts_data['duration']:.1f}s (< 56.5s); "
            "expand script to 175-205 words so final video exceeds 60s."
        )
    tl = compile_timeline(
        script,
        tts_data,
        endcard_handle=handle,
        min_duration=0.0 if allow_short else 61.0,
    )
    sync_errors = audit_timeline_sync(script, tts_data, tl)
    if sync_errors:
        raise RuntimeError(f"Audio-animation sync verification failed: {sync_errors}")
    tl_path = out_dir / "timeline.json"
    tl_path.write_text(tl.model_dump_json(indent=2), encoding="utf-8")

    m4a_path = out_dir / "mixed.m4a"
    mix_audio(out_dir / "voice.wav", tl, m4a_path)

    mp4_path = out_dir / "final.mp4"
    render_video(tl_path, m4a_path, mp4_path)

    write_post_files(script.post, out_dir)
    extract_qa_sheet(mp4_path, out_dir / "qa_sheet.jpg")
    if mark_used:
        mark_trap_used(script.trap_id, DEFAULT_USED)
    return out_dir


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--script", required=True, type=Path)
    parser.add_argument("--out-root", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--handle", default="")
    parser.add_argument("--no-mark-used", action="store_true")
    parser.add_argument("--allow-short", action="store_true")
    args = parser.parse_args()
    out_dir = run_video_pipeline(
        args.script,
        args.out_root,
        handle=args.handle,
        mark_used=not args.no_mark_used,
        allow_short=args.allow_short,
    )
    print(
        json.dumps(
            {
                "output_dir": str(out_dir),
                "video": str(out_dir / "final.mp4"),
                "post": str(out_dir / "post.txt"),
            }
        )
    )


if __name__ == "__main__":
    main()
