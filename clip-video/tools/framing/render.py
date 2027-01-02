"""ffmpeg filters that draw a framing plan as a 1080x1920 picture."""

from tools.framing.geometry import CAMERA_PANEL_H, OUTPUT_H, OUTPUT_W, SCREEN_PANEL_H, Rect
from tools.framing.plan import SPLIT, FramingPlan, Segment

FPS = 60
SEAM_H = 8


def _crop(rect: Rect, height: int) -> str:
    return f"crop={rect.w}:{rect.h}:{rect.x}:{rect.y},scale={OUTPUT_W}:{height}:flags=lanczos,setsar=1"


def segment_filter(segment: Segment, source: str, target: str, prefix: str = "", tag: str = "") -> str:
    """Filter graph for one segment. ``prefix`` runs before the crops (for example a trim)."""
    if segment.mode != SPLIT:
        return f"[{source}]{prefix}{_crop(segment.camera or segment.screen, OUTPUT_H)}[{target}]"
    top, bottom = f"top{tag}", f"bottom{tag}"
    return (
        f"[{source}]{prefix}split[{top}_in][{bottom}_in];"
        f"[{top}_in]{_crop(segment.camera, CAMERA_PANEL_H)}[{top}];"
        f"[{bottom}_in]{_crop(segment.screen, SCREEN_PANEL_H)}[{bottom}];"
        f"[{top}][{bottom}]vstack,"
        f"drawbox=x=0:y={CAMERA_PANEL_H - SEAM_H // 2}:w={OUTPUT_W}:h={SEAM_H}:color=black:t=fill[{target}]"
    )


def plan_filter(plan: FramingPlan, target: str = "stacked") -> str:
    """Filter graph for the whole clip, from [0:v] to [target]."""
    base = f"setpts=PTS-STARTPTS,fps={FPS},"
    count = len(plan.segments)
    if count == 1:
        return segment_filter(plan.segments[0], "0:v", target, prefix=base)
    parts = [f"[0:v]{base}split={count}" + "".join(f"[in{i}]" for i in range(count))]
    for i, segment in enumerate(plan.segments):
        # The last segment stays open, so a rounded duration never drops the last frame.
        end = "" if i == count - 1 else f":end={segment.end:.4f}"
        trim = f"trim=start={segment.start:.4f}{end},setpts=PTS-STARTPTS,"
        parts.append(segment_filter(segment, f"in{i}", f"seg{i}", prefix=trim, tag=str(i)))
    # setpts drops the frame rate from ffmpeg 7 on, so set it again after the joins.
    parts.append("".join(f"[seg{i}]" for i in range(count)) + f"concat=n={count}:v=1:a=0,fps={FPS}[{target}]")
    return ";".join(parts)
