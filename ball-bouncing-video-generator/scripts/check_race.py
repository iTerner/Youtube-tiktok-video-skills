"""Check a race and, optionally, verify its complete render and publishing copy."""

import argparse
import json
from fractions import Fraction
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "engine"))

from new_idea_video_type import constants
from new_idea_video_type.encode import ffmpeg_exe, race_json
from new_idea_video_type.preflight import check_design, analyze, save_analysis
from new_idea_video_type.race.presets import load_file
from new_idea_video_type.race.rules import RaceError
from new_idea_video_type.race.tune import tune
from new_idea_video_type.show.timemap import TimeMap


def plan(path, lane_count=None):
    race = load_file(path)
    check_design(race)
    if race.name != path.stem:
        raise ValueError("Use the TOML filename stem as the race name.")
    if lane_count is not None and len(race.lanes) != lane_count:
        raise ValueError(f"Expected {lane_count} lanes, got {len(race.lanes)}.")
    race, timeline, report = tune(race)
    if not report.passed:
        raise ValueError("Race solver checks failed: " + ", ".join(report.reasons))
    clock = TimeMap(timeline.end_ms, timeline.finish_ms(report.order[0]), race.slowmo_s)
    return race, report, analyze(race, timeline, clock)


def check_race(path, lane_count, *, verify_dir=None):
    race, report, data = plan(path, lane_count)
    if verify_dir is None:
        save_analysis(path.parent, data)
    else:
        analysis = verify_dir / (race.name + ".preflight.json")
        if json.loads(analysis.read_text(encoding="utf-8")) != data:
            raise ValueError("Pre-render analysis does not match the race.")
    print(json.dumps(data, indent=2), flush=True)
    return race, report, data["frames"]


def check_video(path, race, report, frames):
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise ValueError("Put ffprobe on PATH to verify an export.")
    sidecar = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
    if sidecar != json.loads(json.dumps(race_json(race, report))):
        raise ValueError("The render report does not match the race being reviewed.")
    data = json.loads(subprocess.check_output([
        ffprobe, "-v", "error", "-show_streams", "-show_format",
        "-show_packets", "-show_entries",
        "stream=index,codec_type,codec_name,width,height,avg_frame_rate,time_base:"
        "packet=stream_index,pts:format=duration", "-of", "json", str(path),
    ]))
    streams = data["streams"]
    video = next((stream for stream in streams if stream["codec_type"] == "video"), {})
    audio = next((stream for stream in streams if stream["codec_type"] == "audio"), {})
    if (video.get("width"), video.get("height"), video.get("avg_frame_rate")) != (
        constants.WIDTH, constants.HEIGHT, f"{constants.FPS}/1",
    ) or video.get("codec_name") != "h264" or audio.get("codec_name") != "aac":
        raise ValueError("Expected a 1080 × 1920 H.264 MP4 at 60 fps with AAC sound.")
    index = video["index"]
    stamps = sorted(int(packet["pts"]) for packet in data["packets"] if packet["stream_index"] == index)
    steps = {b - a for a, b in zip(stamps, stamps[1:])}
    tick = Fraction(1, constants.FPS) / Fraction(video["time_base"])
    if len(stamps) != frames or steps != {tick}:
        raise ValueError("Export has missing frames or uneven video timestamps.")
    if abs(float(data["format"]["duration"]) - frames / constants.FPS) > 0.03:
        raise ValueError("Export duration and race timing disagree.")
    subprocess.run([ffmpeg_exe(), "-v", "error", "-xerror", "-i", str(path), "-f", "null", "-"], check=True)
    print(f"Verified complete MP4 decode: {path}")


def check_publishing(path):
    copy = json.loads(path.read_text(encoding="utf-8"))
    for field in ("youtube_title", "youtube_description", "tiktok_cover_title", "tiktok_caption"):
        value = copy.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Missing publishing field: {field}")
    title = copy["youtube_title"]
    if len(title) > 100 or len(title.splitlines()) != 1:
        raise ValueError("YouTube title must be one line and at most 100 characters.")
    print(f"Verified publishing copy fields: {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("race", type=Path)
    parser.add_argument("--lanes", type=int, choices=(2, 3, 4), required=True)
    parser.add_argument("--video", type=Path)
    parser.add_argument("--publishing", type=Path)
    args = parser.parse_args()
    try:
        race, report, frames = check_race(args.race, args.lanes, verify_dir=args.video.parent if args.video else None)
        if args.publishing:
            check_publishing(args.publishing)
        if args.video:
            check_video(args.video, race, report, frames)
    except (ValueError, KeyError, StopIteration, OSError, RaceError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
