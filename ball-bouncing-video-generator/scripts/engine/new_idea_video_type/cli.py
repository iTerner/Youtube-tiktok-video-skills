"""Command line for ball races."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import TextIO

from new_idea_video_type.encode import MAX_RENDER_FLOORS, BatchRow, format_batch, preview_race, render_race
from new_idea_video_type.race.numbers import format_count, format_seconds
from new_idea_video_type.race.presets import (
    describe,
    list_ideas,
    list_more,
    list_presets,
    list_wide,
    load_file,
    load_idea,
    load_more,
    load_preset,
    load_wide,
    race_from_lanes,
    race_to_toml,
    with_overrides,
)
from new_idea_video_type.race.rules import RaceError
from new_idea_video_type.race.spec import Race, title_lines
from new_idea_video_type.race.tune import TuneFailed, TuneReport, tune

DEFAULT_OUT = Path(__file__).resolve().parent / "output"
RACE_COMMANDS = ("list", "tune", "preview", "render", "batch")


def main(argv: list[str] | None = None) -> None:
    args = sys.argv[1:] if argv is None else list(argv)
    code = run_race_command(args)
    if code:
        raise SystemExit(code)


def run_race_command(argv: list[str], out: TextIO | None = None, err: TextIO | None = None) -> int:
    out = out or sys.stdout
    err = err or sys.stderr
    args = _race_parser().parse_args(argv)
    if args.command == "render":
        try:
            mp4, pinned, report = render_race(
                _race_from_args(args), args.out, n_frames=args.frames, force=args.force
            )
        except TuneFailed as exc:
            err.write(f"{exc}\n")
            if exc.race is not None:
                out.write(format_report(exc.race, exc.report))
            return 3
        except RaceError as exc:
            err.write(f"{exc}\n")
            return 2
        except (RuntimeError, OSError) as exc:
            err.write(f"{exc}\n")
            return 4
        out.write(format_report(pinned, report))
        out.write(f"{mp4}\n")
        return 0
    if args.command == "preview":
        try:
            paths, pinned, report = preview_race(
                _race_from_args(args), args.out, at_seconds=args.at, force=args.force
            )
        except TuneFailed as exc:
            err.write(f"{exc}\n")
            if exc.race is not None:
                out.write(format_report(exc.race, exc.report))
            return 3
        except RaceError as exc:
            err.write(f"{exc}\n")
            return 2
        except (RuntimeError, OSError) as exc:
            err.write(f"{exc}\n")
            return 4
        out.write(format_report(pinned, report))
        for path in paths:
            out.write(f"{path}\n")
        return 0
    if args.command == "batch":
        return _batch(args, out, err)
    try:
        if args.command == "list":
            for name in list_presets():
                out.write(f"{name:18} {describe(load_preset(name))}\n")
            return 0
        pinned, _, report = tune(_race_from_args(args))
    except RaceError as exc:
        err.write(f"{exc}\n")
        return 2
    out.write(format_report(pinned, report))
    if args.save:
        Path(args.save).write_text(race_to_toml(pinned), encoding="utf-8")
        out.write(f"saved {args.save}\n")
    return 0 if report.passed else 3


def _batch(args, out: TextIO, err: TextIO) -> int:
    if args.all and args.ideas:
        err.write("--all and --ideas are different batches\n")
        return 2
    if args.more and (args.all or args.ideas):
        err.write("--more cannot be combined with --all or --ideas\n")
        return 2
    if args.wide and (args.all or args.ideas or args.more):
        err.write("--wide cannot be combined with --all, --ideas, or --more\n")
        return 2
    if args.all and (args.preset or args.file):
        err.write("--all does not take preset names or --file\n")
        return 2
    if args.ideas and (args.preset or args.file):
        err.write("--ideas does not take preset names or --file\n")
        return 2
    if args.more and (args.preset or args.file):
        err.write("--more does not take preset names or --file\n")
        return 2
    if args.wide and (args.preset or args.file):
        err.write("--wide does not take preset names or --file\n")
        return 2
    if not args.all and not args.ideas and not args.more and not args.wide and not args.preset and not args.file:
        err.write("give preset names, --file, --all, --ideas, --more, or --wide\n")
        return 2
    try:
        if args.all:
            races = [(name, load_preset(name)) for name in list_presets()]
        elif args.ideas:
            races = [(name, load_idea(name)) for name in list_ideas()]
        elif args.more:
            races = [(name, load_more(name)) for name in list_more()]
        elif args.wide:
            races = [(name, load_wide(name)) for name in list_wide()]
        else:
            races = [(name, load_preset(name)) for name in args.preset]
            races += [(Path(path).stem, load_file(path)) for path in args.file]
    except RaceError as exc:
        err.write(f"{exc}\n")
        return 2
    rows = []
    worst = 0
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.more:
        log_name = "more.log"
    elif args.wide:
        log_name = "wide.log"
    elif args.ideas:
        log_name = "ideas.log"
    else:
        log_name = "batch.log"
    log_path = out_dir / log_name
    with log_path.open("w", encoding="utf-8", newline="\n") as log:
        for index, (name, race) in enumerate(races, start=1):
            if args.more or args.wide:
                _note(err, log, f"rendering video {index}/{len(races)}")
                _note(err, log, name)
            else:
                _note(err, log, f"rendering {index}/{len(races)} {name}")
            try:
                mp4, pinned, report = render_race(
                    race, out_dir, n_frames=args.frames, force=args.force, log=log,
                )
            except TuneFailed as exc:
                _note(err, log, f"{name}: {exc}")
                report = exc.report
                gap = report.gaps_ms[0] if report.gaps_ms else 0
                rows.append(BatchRow(name, False, report.winner, gap, report.end_ms, "", ""))
                worst = max(worst, 3)
                continue
            except RaceError as exc:
                _note(err, log, f"{name}: {exc}")
                rows.append(BatchRow(name, False, 0, 0, 0, "", str(exc)))
                worst = max(worst, 2)
                continue
            except (RuntimeError, OSError) as exc:
                _note(err, log, f"{name}: {exc}")
                rows.append(BatchRow(name, False, 0, 0, 0, "", str(exc)))
                worst = max(worst, 4)
                continue
            gap = report.gaps_ms[0] if report.gaps_ms else 0
            rows.append(BatchRow(
                pinned.name, report.passed, report.winner, gap, report.end_ms, str(mp4), "",
            ))
            out.write(f"{mp4}\n")
            out.flush()
            _note(err, log, f"done {index}/{len(races)} {mp4}")
            if not report.passed and not args.force:
                worst = max(worst, 3)
    out.write(format_batch(rows))
    return worst


def _note(err: TextIO, log: TextIO, message: str) -> None:
    """Progress the terminal and batch.log can both show while a render is still running."""
    err.write(message + "\n")
    err.flush()
    log.write(message + "\n")
    log.flush()


def format_report(race: Race, report: TuneReport) -> str:
    winner = race.lanes[report.winner - 1]
    lines = [
        f"{race.name}: {'PASS' if report.passed else 'FAIL'}",
        f"  winner: lane {report.winner} ({winner.name}), bounce period {report.period_ms} ms, "
        f"race ends at {format_seconds(report.end_ms)} s",
    ]
    for place, (lane, gap) in enumerate(zip(report.order[1:], report.gaps_ms), start=2):
        lines.append(f"  place {place}: lane {lane} ({race.lanes[lane - 1].name}) +{format_seconds(gap)} s")
    lines.append(f"  winner trails for {report.trailing:.0%} of the race")
    lines += [f"  {name} = {format_count(value)}" for name, value in report.knobs]
    lines.append("  floor HP: " + ", ".join(format_count(value) for value in race.floors.hp()))
    lines.append("  title: " + " / ".join(title_lines(race)))
    lines += [f"  - {reason}" for reason in report.reasons]
    return "\n".join(lines) + "\n"


def _race_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="new_idea_video_type",
        description="Tune and render ball races (" + ", ".join(RACE_COMMANDS) + ").",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="Print every preset with a one-line description.")
    tune_command = commands.add_parser("tune", help="Solve and tune a race, print the report, render nothing.")
    _add_race_arguments(tune_command)
    tune_command.add_argument("--save", metavar="FILE.toml", help="Write the pinned race to a file.")
    preview_command = commands.add_parser("preview", help="Write PNG frames of a tuned race.")
    _add_race_arguments(preview_command)
    preview_command.add_argument("--at", action="append", type=float, default=None, metavar="S",
                                 help="Video seconds. Repeat for more frames. Default is four story frames.")
    preview_command.add_argument("--out", type=Path, default=DEFAULT_OUT, metavar="DIR")
    preview_command.add_argument("--force", action="store_true")
    render_command = commands.add_parser("render", help="Tune a race and write the mp4, caption, and json.")
    _add_race_arguments(render_command)
    render_command.add_argument("--frames", type=int, default=None, metavar="N", help="Frames to encode. Default is the full video.")
    render_command.add_argument("--out", type=Path, default=DEFAULT_OUT, metavar="DIR", help="Output directory. Default is new_idea_video_type/output.")
    render_command.add_argument("--force", action="store_true", help="Encode even when the tune failed.")
    batch_command = commands.add_parser("batch", help="Render presets in order and print a summary.")
    batch_command.add_argument("preset", nargs="*", help="Preset names, in order.")
    batch_command.add_argument("--file", action="append", default=[], type=Path, help="Race file. Repeatable.")
    batch_command.add_argument("--all", action="store_true", help="Every preset from list.")
    batch_command.add_argument(
        "--ideas", action="store_true",
        help="Every race in ideas/. These are not part of --all.",
    )
    batch_command.add_argument(
        "--more", action="store_true",
        help="Every race in more_ideas/, in filename order. Not part of --all or --ideas.",
    )
    batch_command.add_argument(
        "--wide", action="store_true",
        help="Every race in wide_ideas/, in filename order. Not part of --all, --ideas, or --more.",
    )
    batch_command.add_argument("--frames", type=int, default=None, metavar="N")
    batch_command.add_argument("--out", type=Path, default=DEFAULT_OUT, metavar="DIR")
    batch_command.add_argument("--force", action="store_true")
    return parser


def _add_race_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("preset", nargs="?", help="Preset name (see list).")
    parser.add_argument("--file", type=Path, help="Race file (.toml).")
    parser.add_argument("--lane", action="append", default=[], metavar="LANE", help='One lane, e.g. "1 ball x10/floor". Repeat 2-4 times.')
    parser.add_argument("--winner", help="Lane number 1-4, or random.")
    parser.add_argument("--length", type=float, help="Race seconds (default 60).")
    parser.add_argument("--slowmo", type=float, help="Slow-motion video seconds (default 6).")
    parser.add_argument("--short", action="store_true", help="Same as --length 32 --slowmo 3.")
    parser.add_argument("--floors", type=int, help=f"Floor count for rendering, 5-{MAX_RENDER_FLOORS}.")
    parser.add_argument("--hp", help='Floor HP: "10 x5" or "8,20,10,...".')
    parser.add_argument("--tune", action="append", default=[], metavar="KNOB", help="laneN.count, laneN.rule, hp.base, or hp.last.")
    parser.add_argument("--seed", type=int, help="Picks a random winner and the end-card line.")
    parser.add_argument("--title", help='Two title lines split by "|".')
    parser.add_argument("--chance", help="Line under the title.")
    parser.add_argument("--caption", help="Caption text for the .txt file.")
    parser.add_argument("--subline", help="End-card line under the margin.")


def _race_from_args(args: argparse.Namespace) -> Race:
    sources = [args.preset is not None, args.file is not None, bool(args.lane)]
    if sum(sources) != 1:
        raise RaceError("give exactly one of: a preset name, --file, or --lane flags")
    if args.preset is not None:
        race = load_preset(args.preset)
    elif args.file is not None:
        race = load_file(args.file)
    else:
        race = race_from_lanes(args.lane)
    length, slowmo = (32.0, 3.0) if args.short else (args.length, args.slowmo)
    return with_overrides(
        race,
        winner=args.winner,
        length=length,
        slowmo=slowmo,
        floors=args.floors,
        hp=args.hp,
        tune=args.tune,
        seed=args.seed,
        title=args.title,
        chance=args.chance,
        caption=args.caption,
        subline=args.subline,
    )
