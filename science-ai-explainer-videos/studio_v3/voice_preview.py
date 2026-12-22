"""Voice audition generator for 3Blue1Brown Pair Studio v3.

Generates 6 mastered MP3 clips on a 4-beat AI + Math explainer passage
comparing Edge neural voices (dynamic vs flat prosody) and blended Kokoro.

Usage:
    python -m studio_v3.voice_preview --out ./voice_audition
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, replace
import json
from pathlib import Path
import shutil
import subprocess

from studio_v3.config import StudioConfig, load_config
from studio_v3.voice import get_provider, probe_wav_duration, synthesize_script


@dataclass(frozen=True)
class PreviewBeat:
    id: str
    unit_title: str
    role: str
    say: str
    climax: bool = False
    pause_after_s: float = 0.0


@dataclass(frozen=True)
class PreviewScript:
    title: str
    beats: tuple[PreviewBeat, ...]


@dataclass(frozen=True)
class PreviewVariant:
    filename: str
    label: str
    provider: str
    voice_id: str
    dynamic_prosody: bool
    base_speed: float


AI_MATH_PREVIEW_SCRIPT = PreviewScript(
    title="Why Attention Is Geometry in High Dimensions",
    beats=(
        PreviewBeat(
            id="b01_hook",
            unit_title="The Attention Paradox",
            role="hook",
            say=(
                "Every time a transformer reads a sentence, it multiplies two giant matrices "
                "and somehow discovers grammar, logic, and memory inside a single dot product."
            ),
            climax=False,
            pause_after_s=0.18,
        ),
        PreviewBeat(
            id="b02_wall",
            unit_title="The Dimensionality Wall",
            role="wall",
            say=(
                "Naively, that should collapse. In three dimensions, you can only fit three "
                "perpendicular arrows before they start crowding each other and blurring meaning."
            ),
            climax=False,
            pause_after_s=0.28,
        ),
        PreviewBeat(
            id="b03_climax",
            unit_title="Almost-Orthogonal Space",
            role="climax",
            say=(
                "But in ten thousand dimensions, geometry flips on its head. "
                "Millions of random vectors can sit nearly at right angles to one another, "
                "giving softmax an exponentially vast library of clean, non-interfering keys."
            ),
            climax=True,
            pause_after_s=0.34,
        ),
        PreviewBeat(
            id="b04_payoff",
            unit_title="Geometry as Intelligence",
            role="payoff",
            say=(
                "So attention isn't magic. It's the Johnson-Lindenstrauss lemma hiding in plain sight, "
                "turning raw linear algebra into a searchable map of thought."
            ),
            climax=False,
            pause_after_s=0.30,
        ),
    ),
)

PREVIEW_VARIANTS: tuple[PreviewVariant, ...] = (
    PreviewVariant(
        filename="01_edge_andrew_dynamic.mp3",
        label="Edge AndrewMultilingual + Dynamic Beat Prosody",
        provider="edge",
        voice_id="en-US-AndrewMultilingualNeural",
        dynamic_prosody=True,
        base_speed=1.08,
    ),
    PreviewVariant(
        filename="02_edge_andrew_flat.mp3",
        label="Edge AndrewMultilingual Flat +8%",
        provider="edge",
        voice_id="en-US-AndrewMultilingualNeural",
        dynamic_prosody=False,
        base_speed=1.08,
    ),
    PreviewVariant(
        filename="03_edge_brian_dynamic.mp3",
        label="Edge BrianMultilingual + Dynamic Beat Prosody",
        provider="edge",
        voice_id="en-US-BrianMultilingualNeural",
        dynamic_prosody=True,
        base_speed=1.08,
    ),
    PreviewVariant(
        filename="04_edge_steffan_dynamic.mp3",
        label="Edge SteffanNeural + Dynamic Beat Prosody",
        provider="edge",
        voice_id="en-US-SteffanNeural",
        dynamic_prosody=True,
        base_speed=1.08,
    ),
    PreviewVariant(
        filename="05_edge_ryan_uk_dynamic.mp3",
        label="Edge en-GB-RyanNeural + Dynamic Beat Prosody",
        provider="edge",
        voice_id="en-GB-RyanNeural",
        dynamic_prosody=True,
        base_speed=1.08,
    ),
    PreviewVariant(
        filename="06_kokoro_transatlantic_115x.mp3",
        label="Kokoro 0.6*am_michael+0.4*bm_george @ 1.15x",
        provider="kokoro",
        voice_id="0.6*am_michael+0.4*bm_george",
        dynamic_prosody=True,
        base_speed=1.15,
    ),
)


def _master_wav_to_mp3(
    src_wav: Path,
    dst_mp3: Path,
    *,
    target_lufs: float,
    bitrate: str = "192k",
) -> Path:
    dst_mp3.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(src_wav),
        "-af",
        f"loudnorm=I={target_lufs:.1f}:TP=-1.5:LRA=11",
        "-c:a",
        "libmp3lame",
        "-b:a",
        bitrate,
        str(dst_mp3),
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"ffmpeg MP3 mastering failed (exit {proc.returncode}): {proc.stderr.strip()}"
        )
    return dst_mp3


def generate_ai_math_preview(out_dir: Path, cfg: StudioConfig) -> list[dict]:
    """Generate the 6 mastered MP3 audition clips and write `manifest.json`."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    work_root = out_dir / "_work"
    work_root.mkdir(parents=True, exist_ok=True)

    word_count = sum(len(b.say.split()) for b in AI_MATH_PREVIEW_SCRIPT.beats)
    manifest: list[dict] = []

    try:
        for variant in PREVIEW_VARIANTS:
            variant_voice_cfg = replace(
                cfg.voice,
                provider=variant.provider,
                voice_id=variant.voice_id,
                base_speed=variant.base_speed,
            )
            variant_cfg = replace(cfg, voice=variant_voice_cfg)
            provider = get_provider(
                variant.provider,
                variant_cfg,
                voice_id=variant.voice_id,
            )

            variant_work = work_root / Path(variant.filename).stem
            narration_wav, _words_json, _beats_json = synthesize_script(
                AI_MATH_PREVIEW_SCRIPT,
                variant_work,
                variant_cfg,
                provider=provider,
                dynamic_prosody=variant.dynamic_prosody,
                transcribe=False,
            )

            out_mp3 = out_dir / variant.filename
            _master_wav_to_mp3(
                narration_wav,
                out_mp3,
                target_lufs=cfg.voice.target_lufs,
                bitrate="192k",
            )

            duration_s = round(probe_wav_duration(narration_wav), 3)
            wpm = round(word_count / (duration_s / 60.0), 1) if duration_s > 0 else 0.0

            manifest.append(
                {
                    "filename": variant.filename,
                    "path": str(out_mp3),
                    "label": variant.label,
                    "provider": variant.provider,
                    "voice_id": variant.voice_id,
                    "dynamic_prosody": variant.dynamic_prosody,
                    "base_speed": variant.base_speed,
                    "word_count": word_count,
                    "duration_s": duration_s,
                    "wpm": wpm,
                }
            )
    finally:
        shutil.rmtree(work_root, ignore_errors=True)

    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "passage_title": AI_MATH_PREVIEW_SCRIPT.title,
                "beat_count": len(AI_MATH_PREVIEW_SCRIPT.beats),
                "word_count": word_count,
                "clips": manifest,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate 6 mastered AI+Math voice audition MP3 clips."
    )
    parser.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Output directory for preview MP3 clips and manifest.json",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Optional path to studio_config.yaml",
    )
    args = parser.parse_args(argv)
    cfg = load_config(args.config)
    clips = generate_ai_math_preview(args.out, cfg)
    for clip in clips:
        print(f"{clip['filename']}: {clip['duration_s']:.2f}s ({clip['wpm']:.1f} WPM)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
