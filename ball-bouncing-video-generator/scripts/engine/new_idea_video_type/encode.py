"""Pipe rendered frames and the synth into an H.264 MP4."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

import imageio_ffmpeg

from new_idea_video_type import constants as C
from new_idea_video_type.preflight import MAX_RENDER_FLOORS, analyze, check_design, save_analysis
from new_idea_video_type.audio import synth, write_wav
from new_idea_video_type.race.numbers import format_seconds
from new_idea_video_type.race.presets import race_to_dict
from new_idea_video_type.race.rules import RaceError
from new_idea_video_type.race.spec import Race
from new_idea_video_type.race.tune import TuneFailed, TuneReport, tune
from new_idea_video_type.show.hud import live_name
from new_idea_video_type.show.render import render_frame as render_show_frame, render_rgb
from new_idea_video_type.show.timemap import TimeMap

_FRAME_BYTES = C.WIDTH * C.HEIGHT * 3


def ffmpeg_exe() -> str:
    """Path to the ffmpeg binary shipped with imageio-ffmpeg."""
    return imageio_ffmpeg.get_ffmpeg_exe()


def caption_text(race: Race) -> str:
    """Sidecar caption. A preset caption is kept; otherwise the BONG template."""
    if race.caption:
        return race.caption
    names = " vs ".join(live_name(lane.count, lane.label) for lane in race.lanes)
    return (
        f"{names} — who reaches the bottom first? Pick a side 👇 #oddlysatisfying"
    )


def race_json(race: Race, report: TuneReport) -> dict:
    """Pinned race fields plus the tune report. ``period_ms`` stays inside the race dict."""
    data = race_to_dict(race)
    data["passed"] = report.passed
    data["gaps_ms"] = report.gaps_ms
    data["order"] = report.order
    data["trailing"] = report.trailing
    data["end_ms"] = report.end_ms
    return data


def render_race(
    race: Race,
    dest_dir: Path,
    n_frames: int | None = None,
    force: bool = False,
    log: TextIO | None = None,
) -> tuple[Path, Race, TuneReport]:
    """Tune once, then write ``<name>.mp4``, ``.txt``, and ``.json``.

    Audio is the full clock. ``-t`` trims it to the encoded frame count.
    A failed tune encodes only when ``force`` is set. On any failure after the wav or mp4 exists, both are deleted.
    """
    check_design(race)
    pinned, timeline, report = tune(race)
    if not report.passed and not force:
        raise TuneFailed(report, pinned)

    clock = TimeMap(
        timeline.end_ms,
        timeline.finish_ms(timeline.order()[0]),
        pinned.slowmo_s,
    )
    count = clock.n_frames() if n_frames is None else n_frames
    dest_dir = Path(dest_dir)
    save_analysis(dest_dir, analyze(pinned, timeline, clock))
    mp4 = dest_dir / f"{pinned.name}.mp4"
    fd, wav_name = tempfile.mkstemp(prefix=f"{mp4.stem}-", suffix=".wav", dir=dest_dir)
    os.close(fd)
    wav_path = Path(wav_name)
    try:
        write_wav(wav_path, synth(timeline, clock))
        _mux_race(pinned, timeline, clock, mp4, wav_path, count, log)
        (dest_dir / f"{pinned.name}.txt").write_text(
            caption_text(pinned) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        (dest_dir / f"{pinned.name}.json").write_text(
            json.dumps(race_json(pinned, report), indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    except BaseException:
        mp4.unlink(missing_ok=True)
        raise
    finally:
        wav_path.unlink(missing_ok=True)
    return mp4, pinned, report


def preview_race(
    race: Race,
    dest_dir: Path,
    at_seconds: list[float] | None = None,
    force: bool = False,
) -> tuple[list[Path], Race, TuneReport]:
    """Tune once and write one PNG per video time. Default times are the four story frames."""
    check_design(race)
    pinned, timeline, report = tune(race)
    if not report.passed and not force:
        raise TuneFailed(report, pinned)
    clock = TimeMap(
        timeline.end_ms,
        timeline.finish_ms(timeline.order()[0]),
        pinned.slowmo_s,
    )
    if not at_seconds:
        finish = timeline.finish_ms(timeline.order()[0])
        at_seconds = [
            0.5,
            clock.window[0],
            clock.video_s(finish),
            (clock.n_frames() - 1) / clock.fps,
        ]
    dest_dir = Path(dest_dir)
    save_analysis(dest_dir, analyze(pinned, timeline, clock))
    paths = []
    for index, video_s in enumerate(at_seconds, start=1):
        frame = min(clock.n_frames() - 1, max(0, round(float(video_s) * clock.fps)))
        image = render_show_frame(pinned, timeline, frame, clock)
        path = dest_dir / f"{pinned.name}-{index:02d}.png"
        image.save(path)
        paths.append(path)
    return paths, pinned, report


@dataclass(frozen=True)
class BatchRow:
    name: str
    passed: bool
    winner: int
    gap_ms: int
    end_ms: int
    path: str
    error: str


def format_batch(rows: list[BatchRow]) -> str:
    header = ("name", "result", "winner", "gap", "end")
    body = []
    for row in rows:
        if row.error and row.winner == 0:
            body.append((row.name, "ERROR", "-", "-", "-"))
            continue
        body.append((
            row.name,
            "PASS" if row.passed else "FAIL",
            str(row.winner),
            f"{format_seconds(row.gap_ms)} s",
            f"{format_seconds(row.end_ms)} s",
        ))
    widths = [len(cell) for cell in header]
    for line in body:
        for index, cell in enumerate(line):
            widths[index] = max(widths[index], len(cell))

    def fmt(cols: tuple[str, ...]) -> str:
        return "  ".join(col.ljust(widths[index]) for index, col in enumerate(cols)).rstrip()

    return "\n".join([fmt(header), *(fmt(line) for line in body)]) + "\n"


def _seconds(n_frames: int) -> str:
    if n_frames % C.FPS == 0:
        return str(n_frames // C.FPS)
    return f"{n_frames / C.FPS:.8f}"


def _ffmpeg_cmd(dest: Path, wav_path: Path, seconds: str) -> list[str]:
    return [
        ffmpeg_exe(),
        "-y",
        "-f", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", f"{C.WIDTH}x{C.HEIGHT}",
        "-framerate", str(C.FPS),
        "-i", "pipe:0",
        "-i", str(wav_path),
        "-t", seconds,
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-preset", "veryfast",
        "-crf", "18",
        "-maxrate", "12M",
        "-bufsize", "12M",
        "-c:a", "aac",
        "-b:a", "192k",
        "-movflags", "+faststart",
        "-shortest",
        str(dest),
    ]


def _progress(message: str, log: TextIO | None) -> None:
    """One progress line on stderr, and on the batch log when a batch is running."""
    print(message, file=sys.stderr, flush=True)
    if log is not None:
        log.write(message + "\n")
        log.flush()


def _mux_race(
    race: Race, timeline, clock: TimeMap, dest: Path, wav_path: Path, n_frames: int,
    log: TextIO | None = None,
) -> None:
    cmd = _ffmpeg_cmd(dest, wav_path, _seconds(n_frames))
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        creationflags=creationflags,
    )
    assert proc.stdin is not None
    assert proc.stderr is not None
    stderr_parts: list[bytes] = []

    def _read_stderr() -> None:
        assert proc.stderr is not None
        stderr_parts.append(proc.stderr.read())

    reader = threading.Thread(target=_read_stderr)
    reader.start()
    write_error: BaseException | None = None
    try:
        for index in range(n_frames):
            proc.stdin.write(_race_frame_rgb(race, timeline, index, clock))
            if n_frames >= 30 and index % 60 == 0:
                _progress(f"{race.name}: encoding frame {index + 1}/{n_frames}", log)
        proc.stdin.close()
    except BaseException as exc:
        write_error = exc
        proc.kill()
    finally:
        if proc.stdin is not None and not proc.stdin.closed:
            try:
                proc.stdin.close()
            except OSError:
                pass
        reader.join()
        return_code = proc.wait()
        if proc.stderr is not None:
            proc.stderr.close()
    stderr_text = b"".join(stderr_parts).decode("utf-8", errors="replace")
    if write_error is not None:
        if isinstance(write_error, OSError):
            raise RuntimeError(stderr_text[-2000:]) from write_error
        raise write_error
    if return_code != 0:
        raise RuntimeError(stderr_text[-2000:])


def _race_frame_rgb(race: Race, timeline, index: int, clock: TimeMap) -> bytes:
    raw = render_rgb(race, timeline, index, clock).tobytes()
    if len(raw) != _FRAME_BYTES:
        raise RuntimeError(f"frame {index} is {len(raw)} bytes, expected {_FRAME_BYTES}")
    return raw
