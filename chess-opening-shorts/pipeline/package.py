from __future__ import annotations

import json
import subprocess
from pathlib import Path
from chess_videos.v2.pipeline.script_schema import PostMetadata


def write_post_files(post: PostMetadata, out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    txt = (
        f"=== TIKTOK TITLE ({len(post.tiktok_title)}/90 chars) ===\n"
        f"{post.tiktok_title}\n\n"
        f"=== TIKTOK DESCRIPTION ===\n"
        f"{post.tiktok_description}\n\n"
        f"=== YOUTUBE SHORTS TITLE ({len(post.youtube_title)}/100 chars) ===\n"
        f"{post.youtube_title}\n\n"
        f"=== YOUTUBE SHORTS DESCRIPTION ===\n"
        f"{post.youtube_description}\n\n"
        f"=== HASHTAGS ===\n"
        f"{' '.join(post.hashtags)}\n"
    )
    txt_path = out_dir / "post.txt"
    json_path = out_dir / "post.json"
    txt_path.write_text(txt, encoding="utf-8")
    json_path.write_text(post.model_dump_json(indent=2), encoding="utf-8")
    return txt_path, json_path


def mark_trap_used(trap_id: str, used_path: Path) -> None:
    used = json.loads(used_path.read_text(encoding="utf-8-sig")) if used_path.exists() else []
    if trap_id not in used:
        used.append(trap_id)
        used_path.parent.mkdir(parents=True, exist_ok=True)
        used_path.write_text(json.dumps(used, indent=2), encoding="utf-8")


def extract_qa_sheet(mp4_path: Path, out_jpg: Path) -> Path:
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    dur = float(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "csv=p=0",
                str(mp4_path),
            ],
            text=True,
        ).strip()
    )
    fps = 6.0 / max(1.0, dur)
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            str(mp4_path),
            "-vf",
            f"fps={fps:.4f},scale=360:640,tile=3x2",
            "-frames:v",
            "1",
            str(out_jpg),
        ],
        check=True,
    )
    return out_jpg
