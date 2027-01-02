"""Split-screen framing: streamer camera on top, shared screen below.

    video -> media (frames + cuts) -> camera (where is the streamer)
                                   -> screen (what part of the screen to show)
          -> plan  (one Segment per stable stretch) -> render (ffmpeg filter)
                                                          -> audit  (check the finished clip)
"""

from tools.framing.audit import audit_clip
from tools.framing.plan import (
    FULL_CAMERA,
    FULL_SCREEN,
    SPLIT,
    FramingPlan,
    Segment,
    build_plan,
)
from tools.framing.render import plan_filter, segment_filter

__all__ = [
    "FULL_CAMERA",
    "FULL_SCREEN",
    "SPLIT",
    "FramingPlan",
    "Segment",
    "audit_clip",
    "build_plan",
    "plan_filter",
    "segment_filter",
]
