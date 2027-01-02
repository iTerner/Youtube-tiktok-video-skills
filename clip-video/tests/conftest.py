import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest


@pytest.fixture
def corner_plan():
    """Split plan for a 320x240 camera at the top left of a 1280x720 picture."""
    from tools.framing import SPLIT, FramingPlan, Segment
    from tools.framing.geometry import Rect

    return FramingPlan((Segment(0.0, 60.0, SPLIT, Rect(0, 8, 320, 226), Rect(324, 0, 674, 720)),))
