"""Layout choice and face detection. Split-screen framing lives in ``tools/framing``."""

from pathlib import Path

import cv2
import numpy as np

YUNET_MODEL_PATH = Path(__file__).resolve().parents[1] / "models" / "face_detection_yunet_2023mar.onnx"
_DETECTOR = None


def choose_layout(source_type: str, has_facecam: bool) -> str:
    source_type = (source_type or "").lower()
    if source_type == "irl":
        return "irl_fill"
    if source_type == "just_chatting":
        return "chat_face"
    if has_facecam:
        return "gameplay_stack"
    if source_type == "gaming":
        return "gameplay_crop"
    return "edited_fill"


def read_image(path: Path) -> np.ndarray | None:
    """Like cv2.imread, and it also works in folders with non-English letters on Windows."""
    try:
        return cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
    except (OSError, cv2.error):
        return None


def detect_faces(image: np.ndarray, min_score: float = 0.52) -> list[tuple[int, int, int, int]]:
    """Faces as (x, y, w, h) pixels, from the bundled YuNet model."""
    global _DETECTOR
    if _DETECTOR is None:
        # From memory: OpenCV on Windows cannot open a path with non-English letters.
        model = np.fromfile(YUNET_MODEL_PATH, np.uint8)
        _DETECTOR = cv2.FaceDetectorYN.create("onnx", model, np.empty(0, np.uint8), (320, 320), 0.5, 0.3, 20)
    height, width = image.shape[:2]
    _DETECTOR.setInputSize((width, height))
    _, rows = _DETECTOR.detect(image)
    faces = []
    for row in rows if rows is not None else []:
        x0, y0 = max(0, round(float(row[0]))), max(0, round(float(row[1])))
        x1, y1 = min(width, round(float(row[0] + row[2]))), min(height, round(float(row[1] + row[3])))
        if row[14] >= min_score and x1 - x0 >= 10 and y1 - y0 >= 10:
            faces.append((x0, y0, x1 - x0, y1 - y0))
    return faces


def detect_facecam(frame_path: Path) -> dict | None:
    """Largest face in a picture, as 0..1 fractions."""
    image = read_image(frame_path)
    faces = detect_faces(image) if image is not None else []
    if not faces:
        return None
    height, width = image.shape[:2]
    x, y, w, h = max(faces, key=lambda face: face[2] * face[3])
    return {"x": x / width, "y": y / height, "w": w / width, "h": h / height}


def chat_box_readable(frame_path: Path) -> bool:
    image = read_image(frame_path)
    if image is None:
        return False
    height, width = image.shape[:2]
    if width < 8 or height < 8:
        return False
    strip_w = max(1, int(width * 0.18))
    strips = (image[:, :strip_w], image[:, width - strip_w :])
    for strip in strips:
        gray = cv2.cvtColor(strip, cv2.COLOR_BGR2GRAY)
        if float(gray.std()) < 25:
            continue
        edges = cv2.Canny(gray, 50, 150)
        if float(edges.mean()) / 255.0 >= 0.02:
            return True
    return False
