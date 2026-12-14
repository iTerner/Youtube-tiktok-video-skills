"""Look: frame size, frame rate, colours, and fonts."""

import os
from pathlib import Path

WIDTH = 1080
HEIGHT = 1920
FPS = 60

BLUE = (90, 170, 255)
ORANGE = (255, 122, 48)
GREEN = (72, 220, 130)
PINK = (255, 90, 190)
LANE_COLORS = {"blue": BLUE, "orange": ORANGE, "green": GREEN, "pink": PINK}
DEFAULT_LANE_COLORS = (BLUE, ORANGE, GREEN, PINK)
WHITE = (255, 255, 255)
RULE = (190, 198, 210)

_BUNDLED_FONTS = Path(__file__).with_name("fonts")
_FONT_DIR = os.environ.get("BALL_RACE_FONT_DIR") or (
    str(Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts") if os.name == "nt" else ""
)


def _font_path(native: str, fallback: str | None = None) -> str:
    if _FONT_DIR:
        path = Path(_FONT_DIR) / native
        if path.is_file():
            return str(path)
    return str(_BUNDLED_FONTS / fallback) if fallback else ""


FONT_IMPACT = _font_path("impact.ttf", "DejaVuSans-Bold.ttf")
FONT_ARIAL_BOLD = _font_path("arialbd.ttf", "DejaVuSans-Bold.ttf")
FONT_ARIAL = _font_path("arial.ttf", "DejaVuSans.ttf")
FONT_BAHNSCHRIFT = _font_path("bahnschrift.ttf")
