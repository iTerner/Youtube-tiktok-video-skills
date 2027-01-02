import subprocess
from pathlib import Path

import numpy as np
from PIL import Image


def sample_frames(video_path: Path, dest_dir: Path, fps: float = 1.0) -> list[Path]:
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    pattern = dest_dir / "frame_%06d.jpg"
    subprocess.check_call(
        ["ffmpeg", "-y", "-i", str(video_path), "-vf", f"fps={fps}", str(pattern)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return sorted(dest_dir.glob("frame_*.jpg"))


def frame_signals(frame_paths: list[Path]) -> list[dict]:
    signals = []
    prev = None
    for index, path in enumerate(frame_paths):
        arr = np.asarray(Image.open(path).convert("L"), dtype=np.float32)
        if prev is not None:
            delta = float(np.mean(np.abs(arr - prev)))
            if delta >= 18.0:
                signals.append({"t": float(index), "kind": "frames"})
        prev = arr
    return signals
