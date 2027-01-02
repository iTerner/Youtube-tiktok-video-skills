"""Check a finished clip: is the streamer's face in the top panel?"""

from pathlib import Path

import cv2

from tools.framing.geometry import CAMERA_PANEL_H
from tools.framing.plan import SPLIT, FramingPlan
from tools.layout import detect_faces

MIN_FACE_RATIO = 0.5


def audit_clip(path: Path, plan: FramingPlan, samples: int = 12) -> list[str]:
    """Warnings for a person to review. An empty list is a pass."""
    duration = plan.segments[-1].end
    cap = cv2.VideoCapture(str(path))
    checked = hits = 0
    try:
        for i in range(samples):
            t = duration * (i + 0.5) / samples
            if plan.at(t).mode != SPLIT:
                continue
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
            ok, frame = cap.read()
            if ok:
                checked += 1
                hits += bool(detect_faces(frame[:CAMERA_PANEL_H]))
    finally:
        cap.release()
    if checked and hits / checked < MIN_FACE_RATIO:
        return [f"the top panel shows a face in only {hits} of {checked} sampled frames"]
    return []
