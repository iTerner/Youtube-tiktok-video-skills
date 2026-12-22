"""Typed configuration loader for 3Blue1Brown Pair Studio v3."""

from __future__ import annotations

from dataclasses import dataclass
import importlib.util
import os
from pathlib import Path
import sys
import yaml

V3_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = V3_ROOT / "studio_config.yaml"


def resolve_tts_python(configured: str) -> str:
    """Resolve the Python interpreter for TTS & Whisper portably across Windows/Linux/macOS VMs.

    Order:
      1. ``STUDIO_V3_TTS_PYTHON`` or ``EXPLAIN_TTS_PYTHON`` environment variable.
      2. Explicit configured path if it exists on disk (and is not ``"auto"``).
      3. Current interpreter (``sys.executable``) if ``edge_tts`` is installed in it.
      4. Local ``.venv`` in cwd or ``V3_ROOT`` (Windows ``Scripts/python.exe`` or POSIX ``bin/python``).
      5. Fallback to ``sys.executable``.
    """
    for env_key in ("STUDIO_V3_TTS_PYTHON", "EXPLAIN_TTS_PYTHON"):
        env_val = os.environ.get(env_key, "").strip()
        if env_val and Path(env_val).is_file():
            return env_val

    raw = str(configured or "").strip()
    if raw and raw.lower() != "auto" and Path(raw).is_file():
        return raw

    if importlib.util.find_spec("edge_tts") is not None:
        return sys.executable

    search_roots = [Path.cwd(), V3_ROOT, *V3_ROOT.parents[:3]]
    for root in search_roots:
        for rel in (".venv/Scripts/python.exe", ".venv/bin/python", "venv/Scripts/python.exe", "venv/bin/python"):
            cand = root / rel
            if cand.is_file():
                return str(cand)

    return raw if (raw and raw.lower() != "auto") else sys.executable


@dataclass(frozen=True)
class VoiceConfig:
    provider: str
    voice_id: str
    base_speed: float
    whisper_model: str
    tts_python: str
    aac_bitrate: str
    sample_rate: int
    target_lufs: float
    music_db: float
    sfx_db: float


@dataclass(frozen=True)
class FormatSpec:
    width: int
    height: int
    fps: int
    min_s: float
    max_s: float
    captions_enabled: bool
    closing_motif: bool
    max_static_hold_s: float


@dataclass(frozen=True)
class SafeZone:
    top: int
    bottom: int
    right_rail_x: int
    right_rail_y: int
    caption_y: int


@dataclass(frozen=True)
class StudioConfig:
    voice: VoiceConfig
    short: FormatSpec
    long: FormatSpec
    safe_zone: SafeZone
    palette: dict[str, str]

    def format_spec(self, fmt: str) -> FormatSpec:
        if fmt == "short":
            return self.short
        if fmt == "long":
            return self.long
        raise ValueError(f"Unknown format {fmt!r}; expected 'short' or 'long'")

    def color(self, token: str) -> str:
        if token.startswith("#"):
            return token
        if token not in self.palette:
            raise KeyError(f"Unknown palette token {token!r}")
        return self.palette[token]


def load_config(path: Path | None = None) -> StudioConfig:
    cfg_path = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    v = raw["voice"]
    fmts = raw["formats"]
    return StudioConfig(
        voice=VoiceConfig(
            provider=str(v["provider"]),
            voice_id=str(v["voice_id"]),
            base_speed=float(v["base_speed"]),
            whisper_model=str(v["whisper_model"]),
            tts_python=resolve_tts_python(str(v.get("tts_python", "auto"))),
            aac_bitrate=str(v["aac_bitrate"]),
            sample_rate=int(v["sample_rate"]),
            target_lufs=float(v["target_lufs"]),
            music_db=float(v["music_db"]),
            sfx_db=float(v["sfx_db"]),
        ),
        short=FormatSpec(**fmts["short"]),
        long=FormatSpec(**fmts["long"]),
        safe_zone=SafeZone(**raw["safe_zone"]),
        palette={str(k): str(val) for k, val in raw["palette"].items()},
    )
