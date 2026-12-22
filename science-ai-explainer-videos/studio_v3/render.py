"""Beat-parallel 60 FPS Vulkan renderer and audio/video muxer for Studio v3."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import importlib.util
import inspect
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Callable

import manimgx as m
from manimgx.rendering.film import Cut, Frame

from studio_v3.config import StudioConfig, load_config
from studio_v3.music import master_final_audio
from studio_v3.qa import probe_media
from studio_v3.scene import StudioScene

CRF = "18"
PRESET = "fast"


def _load_module(scene_file: Path) -> Any:
    path = Path(scene_file).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Scene file not found: {path}")
    mod_name = f"_studio_v3_scene_{abs(hash(str(path)))}"
    spec = importlib.util.spec_from_file_location(mod_name, str(path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not create module spec for {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


def load_scene_class(scene_file: Path) -> type[StudioScene]:
    """Dynamically load a scene module and return its `StudioScene` subclass."""
    mod = _load_module(scene_file)
    candidates: list[type[StudioScene]] = []
    for _, obj in inspect.getmembers(mod, inspect.isclass):
        if issubclass(obj, StudioScene) and obj is not StudioScene and obj.__module__ == mod.__name__:
            candidates.append(obj)
    if not candidates:
        for _, obj in inspect.getmembers(mod, inspect.isclass):
            if issubclass(obj, StudioScene) and obj is not StudioScene:
                candidates.append(obj)
    if not candidates:
        raise ValueError(f"No StudioScene subclass found in {scene_file}")
    return candidates[0]


def load_hero_thumb_fn(scene_file: Path) -> Callable[[Path], Any] | None:
    """Return optional `render_hero_thumb(out_path: Path)` function from a scene module."""
    mod = _load_module(scene_file)
    fn = getattr(mod, "render_hero_thumb", None)
    return fn if callable(fn) else None


def _run_ffmpeg(args: list[str]) -> None:
    res = subprocess.run(args, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg failed (exit {res.returncode}): {res.stderr[-1200:]}")


def _open_encoder(path: Path, width: int, height: int, fps: int, pix_fmt: str = "rgba") -> subprocess.Popen:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    return subprocess.Popen(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            pix_fmt,
            "-s",
            f"{width}x{height}",
            "-r",
            str(fps),
            "-i",
            "-",
            "-c:v",
            "libx264",
            "-preset",
            PRESET,
            "-crf",
            CRF,
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(path),
        ],
        stdin=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


class _RangeRecorder:
    """Pipe manimgx frames in [first, stop) directly to ffmpeg (libx264 yuv420p)."""

    def __init__(
        self,
        path: Path,
        width: int,
        height: int,
        fps: int,
        first: int = 0,
        stop: int | None = None,
    ) -> None:
        self.path = Path(path)
        self.width = int(width)
        self.height = int(height)
        self.fps = int(fps)
        self.first = int(first)
        self.stop = int(stop) if stop is not None else None
        self.written = 0
        self.last: bytes | None = None
        self.encoder: subprocess.Popen | None = None
        self._rgba_bytes = self.width * self.height * 4
        self._rgb_bytes = self.width * self.height * 3

    def _ensure_encoder(self, sample_frame: bytes) -> subprocess.Popen:
        if self.encoder is None:
            if len(sample_frame) == self._rgb_bytes:
                pix_fmt = "rgb24"
            else:
                pix_fmt = "rgba"
            self.encoder = _open_encoder(self.path, self.width, self.height, self.fps, pix_fmt=pix_fmt)
        return self.encoder

    def __call__(self, frame: Frame) -> None:
        lo = int(frame.index)
        hi = lo + int(frame.repeat)

        if self.stop is not None and lo >= self.stop:
            raise Cut()
        if hi <= self.first:
            return

        effective_hi = min(hi, self.stop) if self.stop is not None else hi
        count = effective_hi - max(lo, self.first)
        if count <= 0:
            return

        raw = frame.pixels()
        enc = self._ensure_encoder(raw)
        assert enc.stdin is not None
        self.last = raw
        for _ in range(count):
            enc.stdin.write(raw)
        self.written += count

    def close(self) -> int:
        if self.encoder is None:
            raise RuntimeError(
                f"No frames were rendered for range [{self.first}, {self.stop}) into {self.path}"
            )
        assert self.encoder.stdin is not None
        padded = 0
        if self.stop is not None:
            missing = (self.stop - self.first) - self.written
            if missing > 0 and self.last is not None:
                for _ in range(missing):
                    self.encoder.stdin.write(self.last)
                self.written += missing
                padded = missing

        self.encoder.stdin.close()
        stderr_bytes = self.encoder.stderr.read() if self.encoder.stderr is not None else b""
        rc = self.encoder.wait()
        if rc != 0:
            raise RuntimeError(
                f"ffmpeg encode failed (exit {rc}): {stderr_bytes.decode('utf-8', errors='replace')[-1000:]}"
            )
        return padded


def _configure_manim(width: int, height: int, fps: int, cfg: StudioConfig) -> None:
    m.config.pixel_width = int(width)
    m.config.pixel_height = int(height)
    m.config.frame_rate = int(fps)
    m.config.background_color = cfg.color("black")


def _locate_project_file(out_dir: Path, scene_file: Path, filename: str) -> Path | None:
    candidates = [
        out_dir / filename,
        out_dir.parent / "audio" / filename,
        scene_file.parent / "audio" / filename,
        scene_file.parent / filename,
    ]
    for p in candidates:
        if p.is_file():
            return p
    return None


def _render_range(
    scene_file: Path,
    fmt: str,
    out_mp4: Path,
    cfg: StudioConfig,
    *,
    width: int,
    height: int,
    fps: int,
    first: int,
    stop: int | None,
    beats_path: Path | None,
    words_path: Path | None,
    metadata_out_dir: Path | None,
) -> Path:
    _configure_manim(width, height, fps, cfg)
    scene_cls = load_scene_class(scene_file)
    scene = scene_cls(
        cfg=cfg,
        fmt=fmt,
        beats_path=beats_path,
        words_path=words_path,
        out_dir=metadata_out_dir,
    )
    recorder = _RangeRecorder(out_mp4, width, height, fps, first=first, stop=stop)
    try:
        scene.render(frames=recorder)
    except Cut:
        pass
    finally:
        recorder.close()
    return out_mp4


def _concat_chunks(chunks: list[Path], dest_mp4: Path) -> Path:
    if len(chunks) == 1:
        shutil.copy2(chunks[0], dest_mp4)
        return dest_mp4

    dest_mp4.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w",
        suffix=".txt",
        dir=dest_mp4.parent,
        delete=False,
        encoding="utf-8",
    ) as listing:
        for c in chunks:
            escaped = Path(c).resolve().as_posix().replace("'", "'\\''")
            listing.write(f"file '{escaped}'\n")
        list_path = Path(listing.name)

    try:
        _run_ffmpeg(
            [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(list_path),
                "-c:v",
                "copy",
                "-movflags",
                "+faststart",
                str(dest_mp4),
            ]
        )
    finally:
        list_path.unlink(missing_ok=True)
    return dest_mp4


def _mux_video_audio(
    silent_mp4: Path,
    audio_wav: Path,
    dest_mp4: Path,
    cfg: StudioConfig,
) -> Path:
    dest_mp4.parent.mkdir(parents=True, exist_ok=True)
    _run_ffmpeg(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(silent_mp4),
            "-i",
            str(audio_wav),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            str(cfg.voice.aac_bitrate),
            "-ar",
            str(int(cfg.voice.sample_rate)),
            "-ac",
            "2",
            "-movflags",
            "+faststart",
            str(dest_mp4),
        ]
    )
    return dest_mp4


def _compute_frame_ranges(total_frames: int, workers: int) -> list[tuple[int, int]]:
    n_workers = max(1, min(int(workers), total_frames))
    base = total_frames // n_workers
    rem = total_frames % n_workers
    ranges: list[tuple[int, int]] = []
    cur = 0
    for i in range(n_workers):
        length = base + (1 if i < rem else 0)
        ranges.append((cur, cur + length))
        cur += length
    return ranges


def render_video(
    scene_file: Path,
    fmt: str,
    out_dir: Path,
    cfg: StudioConfig,
    *,
    workers: int = 4,
    fps_override: int | None = None,
    width_override: int | None = None,
    height_override: int | None = None,
    mix_audio: bool = True,
) -> Path:
    """Render a StudioScene to MP4 (single-process or beat-range parallel) and mix audio."""
    spec = cfg.format_spec(fmt)
    width = int(width_override) if width_override is not None else int(spec.width)
    height = int(height_override) if height_override is not None else int(spec.height)
    fps = int(fps_override) if fps_override is not None else int(spec.fps)

    scene_path = Path(scene_file).resolve()
    dest_dir = Path(out_dir).resolve()
    dest_dir.mkdir(parents=True, exist_ok=True)

    beats_path = _locate_project_file(dest_dir, scene_path, "beats.json")
    words_path = _locate_project_file(dest_dir, scene_path, "words.json")
    voice_path = _locate_project_file(dest_dir, scene_path, "narration_voice.wav")

    target_duration_s: float | None = None
    if voice_path is not None:
        target_duration_s = float(probe_media(voice_path)["duration"])
    elif beats_path is not None:
        raw_beats = json.loads(beats_path.read_text(encoding="utf-8"))
        if isinstance(raw_beats, list) and raw_beats:
            target_duration_s = max(float(b.get("end", 0.0)) for b in raw_beats)

    target_frames: int | None = None
    if target_duration_s is not None and target_duration_s > 0.0:
        target_frames = max(1, int(round(target_duration_s * fps)))

    silent_mp4 = dest_dir / "_video_silent.mp4"
    final_mp4 = dest_dir / "video.mp4"

    use_parallel = (
        int(workers) > 1
        and target_frames is not None
        and target_duration_s is not None
        and target_duration_s >= 8.0
    )

    if not use_parallel:
        _render_range(
            scene_path,
            fmt,
            silent_mp4,
            cfg,
            width=width,
            height=height,
            fps=fps,
            first=0,
            stop=target_frames,
            beats_path=beats_path,
            words_path=words_path,
            metadata_out_dir=dest_dir,
        )
    else:
        assert target_frames is not None
        ranges = _compute_frame_ranges(target_frames, int(workers))
        chunks_dir = dest_dir / "_chunks"
        chunks_dir.mkdir(parents=True, exist_ok=True)
        chunk_paths: list[Path] = []

        def _spawn_worker(idx: int, first: int, stop: int, write_meta: bool) -> Path:
            chunk_mp4 = chunks_dir / f"chunk_{idx:03d}.mp4"
            cmd = [
                sys.executable,
                "-m",
                "studio_v3.render",
                "--_worker",
                "--scene",
                str(scene_path),
                "--format",
                fmt,
                "--out",
                str(chunk_mp4),
                "--width",
                str(width),
                "--height",
                str(height),
                "--fps",
                str(fps),
                "--first",
                str(first),
                "--stop",
                str(stop),
            ]
            if beats_path is not None:
                cmd += ["--beats", str(beats_path)]
            if words_path is not None:
                cmd += ["--words", str(words_path)]
            if write_meta:
                cmd += ["--meta-dir", str(dest_dir)]
            res = subprocess.run(cmd, capture_output=True, text=True, check=False)
            if res.returncode != 0:
                raise RuntimeError(
                    f"Render worker {idx} [{first}, {stop}) failed (exit {res.returncode}): "
                    f"{res.stderr[-1200:]}"
                )
            return chunk_mp4

        ordered: dict[int, Path] = {}
        last_idx = len(ranges) - 1
        with ThreadPoolExecutor(max_workers=int(workers)) as pool:
            futures = {
                pool.submit(_spawn_worker, idx, f0, f1, idx == last_idx): idx
                for idx, (f0, f1) in enumerate(ranges)
            }
            for fut in as_completed(futures):
                idx = futures[fut]
                ordered[idx] = fut.result()

        chunk_paths = [ordered[i] for i in range(len(ranges))]
        _concat_chunks(chunk_paths, silent_mp4)
        shutil.rmtree(chunks_dir, ignore_errors=True)

    if mix_audio and voice_path is not None:
        audio_master = dest_dir / "audio_master.wav"
        master_final_audio(
            voice_path,
            beats_path if beats_path is not None else dest_dir / "beats.json",
            dest_dir / "sfx_cues.json",
            audio_master,
            cfg,
            is_short=(fmt == "short"),
        )
        _mux_video_audio(silent_mp4, audio_master, final_mp4, cfg)
        silent_mp4.unlink(missing_ok=True)
    else:
        if final_mp4.exists():
            final_mp4.unlink()
        silent_mp4.replace(final_mp4)

    return final_mp4


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Studio v3 60 FPS Vulkan renderer.")
    parser.add_argument("--scene", required=True, type=Path, help="Path to scene.py")
    parser.add_argument("--format", dest="fmt", required=True, choices=["short", "long"])
    parser.add_argument("--out", type=Path, default=None, help="Output directory (or chunk path in worker mode)")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--no-mix-audio", action="store_true")
    parser.add_argument("--width", type=int, default=None)
    parser.add_argument("--height", type=int, default=None)
    parser.add_argument("--fps", type=int, default=None)

    # Internal parallel worker flags
    parser.add_argument("--_worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--first", type=int, default=0, help=argparse.SUPPRESS)
    parser.add_argument("--stop", type=int, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--beats", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--words", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--meta-dir", type=Path, default=None, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    cfg = load_config(args.config)

    if args._worker:
        spec = cfg.format_spec(args.fmt)
        _render_range(
            args.scene,
            args.fmt,
            args.out,
            cfg,
            width=args.width or spec.width,
            height=args.height or spec.height,
            fps=args.fps or spec.fps,
            first=args.first,
            stop=args.stop,
            beats_path=args.beats,
            words_path=args.words,
            metadata_out_dir=args.meta_dir,
        )
        return 0

    out_dir = args.out if args.out is not None else (args.scene.resolve().parent / "out")
    out_mp4 = render_video(
        args.scene,
        args.fmt,
        out_dir,
        cfg,
        workers=args.workers,
        fps_override=args.fps,
        width_override=args.width,
        height_override=args.height,
        mix_audio=not args.no_mix_audio,
    )
    print(f"Rendered: {out_mp4}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
