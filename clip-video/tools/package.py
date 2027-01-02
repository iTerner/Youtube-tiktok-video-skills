import re
import shutil
from pathlib import Path

from tools.copycheck import CLIP_TXT_FIELDS

KEEP_ANALYSIS = (
    "transcript.json",
    "transcript_map.txt",
    "captions.json",
    "candidates.json",
    "notes.txt",
    "run-note.txt",
    "review.json",
    "prefill.json",
)


def write_zero_clip_run(output_dir: Path, reason: str) -> Path:
    analysis = Path(output_dir) / "analysis"
    analysis.mkdir(parents=True, exist_ok=True)
    note = analysis / "run-note.txt"
    note.write_text(reason.strip() + "\n", encoding="utf-8")
    return note


def write_clip_txt(path: Path, fields: dict, source: str = "") -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"{label}: {fields[key]}" for label, key in CLIP_TXT_FIELDS]
    if source:
        lines.append(f"Source: {source}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def read_clip_txt(path: Path) -> dict:
    """The fields of clip_XX.txt. A value goes on until the next label."""
    keys = dict(CLIP_TXT_FIELDS) | {"Source": "source"}
    label = "|".join(re.escape(name) for name in keys)
    parts = re.split(rf"^({label}): ", Path(path).read_text(encoding="utf-8"), flags=re.M)[1:]
    return {keys[name]: value.strip() for name, value in zip(parts[::2], parts[1::2])}


def add_to_hub(output_dir: Path, hub_dir: Path) -> list[Path]:
    """Copy each kept clip of one run into its own subfolder of the hub.

    ``HUB/03_xqc_fires_his_ai_boss/`` holds the video, the cover and the copy under
    that same name. The number goes on from the clips that the hub already has. A
    clip that is in the hub already gets updated in place.
    """
    hub_dir = Path(hub_dir)
    hub_dir.mkdir(parents=True, exist_ok=True)
    folders = sorted(path for path in hub_dir.iterdir() if path.is_dir())
    by_source = {read_clip_txt(txt).get("source"): folder for folder in folders for txt in folder.glob("*.txt")}
    added = []
    for video in sorted(Path(output_dir).glob("clip_*.mp4")):
        fields = read_clip_txt(video.with_suffix(".txt"))
        folder = by_source.get(fields.get("source"))
        if folder is None:
            taken = [int(match[1]) for path in folders + added if (match := re.match(r"(\d+)_", path.name))]
            slug = re.sub(r"[^a-z0-9]+", "_", fields["youtube_title"].lower()).strip("_")
            folder = hub_dir / f"{max(taken, default=0) + 1:02d}_{slug}"
        folder.mkdir(exist_ok=True)
        for suffix in (".mp4", ".jpg", ".txt"):
            shutil.copy2(video.with_suffix(suffix), folder / f"{folder.name}{suffix}")
        added.append(folder)
    return added


def publish_analysis(work_dir: Path, output_dir: Path) -> None:
    analysis = Path(output_dir) / "analysis"
    analysis.mkdir(parents=True, exist_ok=True)
    work_dir = Path(work_dir)
    for name in KEEP_ANALYSIS:
        src = work_dir / name
        if src.exists():
            shutil.copy2(src, analysis / name)


def cleanup_work(work_dir: Path) -> None:
    work_dir = Path(work_dir)
    if work_dir.exists():
        shutil.rmtree(work_dir)
