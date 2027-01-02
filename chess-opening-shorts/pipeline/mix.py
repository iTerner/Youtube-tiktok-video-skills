from __future__ import annotations

import argparse
import json
import random
import subprocess
from pathlib import Path
import numpy as np
import soundfile as sf
from chess_videos.v2.pipeline.script_schema import TimelineDoc
from chess_videos.v2.pipeline.sfx import SR, generate_sfx_bank

DEFAULT_SFX_DIR = Path(__file__).resolve().parents[1] / "assets" / "sfx_cache"
DEFAULT_MUSIC_DIR = Path(__file__).resolve().parents[1] / "assets" / "music"


def mix_audio(
    voice_wav: Path,
    timeline: TimelineDoc,
    out_m4a: Path,
    music_dir: Path | None = DEFAULT_MUSIC_DIR,
    sfx_dir: Path = DEFAULT_SFX_DIR,
) -> Path:
    voice, sr = sf.read(str(voice_wav), dtype="float32")
    if voice.ndim > 1:
        voice = voice.mean(axis=1)
    if sr != SR:
        raise ValueError(f"Expected {SR} Hz voice.wav, got {sr}")

    total_samples = max(len(voice), int(np.ceil(timeline.duration * SR)))
    mix = np.zeros(total_samples, dtype=np.float32)
    mix[: len(voice)] += voice

    bank = generate_sfx_bank(sfx_dir)
    loaded = {k: sf.read(str(p), dtype="float32")[0] for k, p in bank.items()}

    for ev in timeline.sfx:
        clip = loaded[ev.kind] * float(ev.gain) * 0.55
        idx = int(round(ev.t * SR))
        if 0 <= idx < total_samples:
            end = min(total_samples, idx + len(clip))
            mix[idx:end] += clip[: end - idx]

    out_m4a.parent.mkdir(parents=True, exist_ok=True)

    # Optional ultra-subtle music bed (-28 dB) if user added royalty-free tracks
    if music_dir and music_dir.exists():
        tracks = [p for p in music_dir.iterdir() if p.suffix.lower() in {".mp3", ".wav", ".m4a"}]
        if tracks:
            chosen = random.choice(tracks)
            bed_wav = out_m4a.with_suffix(".bed.wav")
            subprocess.run(
                [
                    "ffmpeg", "-v", "error", "-y", "-stream_loop", "-1", "-i", str(chosen),
                    "-t", str(timeline.duration), "-ar", str(SR), "-ac", "1", str(bed_wav),
                ],
                check=True,
            )
            bed, _ = sf.read(str(bed_wav), dtype="float32")
            n = min(total_samples, len(bed))
            mix[:n] += bed[:n] * 0.04  # approx -28 dB
            bed_wav.unlink(missing_ok=True)

    peak = float(np.max(np.abs(mix)))
    if peak > 0.95:
        mix = mix / peak * 0.95

    raw_wav = out_m4a.with_suffix(".raw_mix.wav")
    stereo = np.stack([mix, mix], axis=1)
    sf.write(str(raw_wav), stereo, SR, subtype="PCM_16")

    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-y", "-i", str(raw_wav),
            "-af", "loudnorm=I=-14:TP=-1.5:LRA=4",
            "-ar", str(SR), "-ac", "2", "-c:a", "aac", "-b:a", "192k",
            str(out_m4a),
        ],
        check=True,
    )
    raw_wav.unlink(missing_ok=True)
    return out_m4a


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--voice", required=True, type=Path)
    parser.add_argument("--timeline", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    tl = TimelineDoc(**json.loads(args.timeline.read_text(encoding="utf-8")))
    mix_audio(args.voice, tl, args.out)


if __name__ == "__main__":
    main()
