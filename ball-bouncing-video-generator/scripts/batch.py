"""Snapshot reviewed files and stage approved revisions for Drive."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess

from check_race import check_publishing, check_race, check_video, load_file


def digest(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected a regular file: {path}")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(root, pairs, stage=None):
    manifest = root / "manifest.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    rows = data["races"]
    names = [row["slug"] for row in rows]
    if any(not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name) or name == "manifest"
           for name in names) or len(set(names)) != len(names):
        raise ValueError("Use unique lowercase hyphenated slugs, excluding manifest.")
    races = [load_file(root / f"{name}.toml") for name in names]
    if pairs < 1 or len(rows) != 2 * pairs or sum(len(r.lanes) == 2 for r in races) != pairs:
        raise ValueError(f"Expected {pairs} two-lane and {pairs} multi-lane races.")
    if len({r.floors.count for r in races}) != 1:
        raise ValueError("Use the same floor count throughout the batch.")
    seen = set()
    files = {}
    for row, race in zip(rows, races):
        slug = row["slug"]
        rules = tuple(sorted((repr(l.count_rule), repr(l.damage_rule)) for l in race.lanes))
        if rules in seen:
            raise ValueError(f"Repeated lane rules in {slug}. Vary the matchup.")
        seen.add(rules)
        paths = [root / f"{slug}.{ext}" for ext in ("toml", "mp4", "json", "txt", "publish.json")]
        source, video, report, caption, copy = paths
        analysis = root / f"{slug}.preflight.json"
        paths.append(analysis)
        hashes = {p.name: digest(p) for p in paths}
        previous = row.get("sha256", {})
        changed = hashes != previous
        if stage is not None:
            if changed or row.get("review") != "approved" or row.get("files") != list(hashes):
                raise ValueError(f"{slug} needs review and explicit approval before staging.")
        elif changed:
            tuned, result, frames = check_race(source, len(race.lanes), verify_dir=root)
            metrics = json.loads(analysis.read_text(encoding="utf-8"))
            if any(previous.get(p.name) != hashes[p.name] for p in (source, video, report)):
                check_video(video, tuned, result, frames)
            check_publishing(copy)
            if caption.read_text(encoding="utf-8").strip() != json.loads(
                    copy.read_text(encoding="utf-8"))["tiktok_caption"].strip():
                raise ValueError(f"{slug} caption and publishing JSON disagree.")
            row.update(revision=row.get("revision", 1) + int(bool(previous)),
                       review="pending", sha256=hashes, files=list(hashes),
                       lanes=len(race.lanes), floors=race.floors.count, winner=metrics["winner"],
                       pattern=metrics["comeback"]["pattern"],
                       matchup=sorted([x["count_increment"], x["hit_power"]] for x in metrics["settings"]))
        files.update(hashes)
    data["status"] = "approved" if all(r["review"] == "approved" for r in rows) else "awaiting_review"
    if stage is not None:
        stage.mkdir(parents=True, exist_ok=False)
        for name, expected in files.items():
            shutil.copyfile(root / name, stage / name)
            if digest(stage / name) != expected:
                raise ValueError(f"Staged copy changed: {name}. Do not upload.")
    temp = root / "manifest.json.tmp"
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(manifest)
    if stage is not None:
        shutil.copyfile(manifest, stage / manifest.name)
    print(data["status"], len(rows), "videos", len(files) + 1, "files including manifest")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--pairs", type=int, default=1)
    parser.add_argument("--stage", type=Path, help="New directory, only after user approval")
    args = parser.parse_args()
    try:
        run(args.root, args.pairs, args.stage)
    except (ValueError, KeyError, OSError, StopIteration, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Batch check failed: {exc}\n")
