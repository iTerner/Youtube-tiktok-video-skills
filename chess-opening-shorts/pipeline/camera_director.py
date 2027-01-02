from __future__ import annotations

import re
from typing import Any

from chess_videos.v2.pipeline.script_schema import (
    BeatSpec,
    CameraPreset,
    ShotType,
    TimelineCamera,
)

SQUARE_RE = re.compile(r"^[a-h][1-8]$", re.IGNORECASE)
MATE_PRESETS: set[str] = {"hover_mate", "mate_low"}

SHOT_DESIRED_ZOOM: dict[ShotType, float] = {
    "establish": 1.0,
    "sacrifice_focus": 1.44,
    "king_hunt": 1.34,
    "hover_mate": 1.62,
    "checkmate_hero": 1.44,
}


def square_to_world(sq: str, perspective: str = "white") -> tuple[float, float]:
    """Convert algebraic square (e.g. 'e4') to board world coordinates (x, z)."""
    file_idx = ord(sq[0].lower()) - ord("a")
    rank_idx = int(sq[1]) - 1
    if perspective == "black":
        return (3.5 - file_idx, rank_idx - 3.5)
    return (file_idx - 3.5, 3.5 - rank_idx)


def max_safe_offset(zoom: float) -> tuple[float, float]:
    """Law 2: Viewport-edge clamping so empty dark table void is never exposed."""
    if zoom <= 1.0:
        return (0.0, 0.0)
    max_x = max(0.0, (8.4 - 8.2 / zoom) / 2.0)
    max_z = max(0.0, (8.4 - 8.2 / zoom) / 2.0 + 0.45)
    return (round(max_x, 3), round(max_z, 3))


def fit_zoom_for_squares(
    squares: list[str],
    perspective: str,
    desired_zoom: float,
) -> tuple[float, float, float]:
    """Law 2 + Law 5: Compute edge-clamped (target_x, target_z, safe_zoom) keeping 100% of squares in-frame."""
    valid_sqs = [sq for sq in squares if SQUARE_RE.match(sq)]
    if not valid_sqs or desired_zoom <= 1.0:
        return (0.0, 0.0, 1.0)

    coords = [square_to_world(sq, perspective) for sq in valid_sqs]
    xs = [c[0] for c in coords]
    zs = [c[1] for c in coords]
    cx = (min(xs) + max(xs)) / 2.0
    cz = (min(zs) + max(zs)) / 2.0

    z = float(desired_zoom)
    while z >= 1.15 - 1e-9:
        max_x, max_z = max_safe_offset(z)
        tx = max(-max_x, min(max_x, cx))
        tz = max(-max_z, min(max_z, cz))
        half_w = 4.1 / z - 0.60
        half_h = 5.2 / z - 0.65
        if all(abs(x - tx) <= half_w and abs(z_sq - tz) <= half_h for x, z_sq in coords):
            return (round(tx, 3), round(tz, 3), round(z, 3))
        z -= 0.04

    return (0.0, 0.0, 1.0)


def classify_beat_shot(
    beat: BeatSpec,
    beat_start_ply: int,
    has_check: bool,
    has_mate: bool,
) -> ShotType:
    """Law 1 + Law 3: Classify a beat into one of the 5 deliberate director shot types."""
    if beat.shot_type is not None:
        return beat.shot_type
    if has_mate or beat.hover_mate:
        return "checkmate_hero"
    if (
        beat.camera == "wide"
        or beat_start_ply < 2
        or beat.rewind_plies > 0
        or beat.rewind_to_ply is not None
        or (beat.banner is not None and beat.banner.color == "mystery")
    ):
        return "establish"
    if any(sym in ("!!", "??") for sym in beat.move_badges.values()):
        return "sacrifice_focus"
    if (
        has_check
        or (beat.banner is not None and beat.banner.color in ("red", "green"))
        or (beat.camera is not None and beat.camera != "wide")
    ):
        return "king_hunt"
    return "establish"


def _select_preset(shot_type: ShotType, zoom: float, requested: CameraPreset | None) -> CameraPreset:
    if shot_type == "hover_mate":
        return "hover_mate"
    if shot_type == "checkmate_hero":
        return "mate_low"
    if zoom <= 1.01 or shot_type == "establish":
        return "wide"
    if requested in ("zoom_kingside", "zoom_queenside", "zoom_center"):
        return requested
    return "zoom_center"


def plan_camera_shots(
    beat_contexts: list[dict[str, Any]],
    perspective: str,
    hook_end: float = 2.0,
) -> list[TimelineCamera]:
    """Laws 1–5: Plan full-video camera choreography with hysteresis merging."""
    raw_shots: list[TimelineCamera] = [
        TimelineCamera(
            t_start=0.0,
            t_end=round(max(2.0, float(hook_end)), 3),
            preset="wide",
            target_x=0.0,
            target_z=0.0,
            zoom=1.0,
            yaw_deg=0.0,
        )
    ]

    for ctx in beat_contexts:
        beat: BeatSpec = ctx["beat"]
        t0 = float(ctx["t0"])
        t1 = float(ctx["t1"])
        beat_start_ply = int(ctx.get("beat_start_ply", 0))
        active_squares: list[str] = list(ctx.get("active_squares", []))
        focus_sq: str | None = ctx.get("focus_sq")
        has_check = bool(ctx.get("has_check", False))
        has_mate = bool(ctx.get("has_mate", False))
        hover_mate_info: dict[str, Any] | None = ctx.get("hover_mate_info")

        if hover_mate_info is not None:
            t_hover = float(hover_mate_info["t_hover"])
            t_cam_push = float(hover_mate_info.get("t_cam_push", t_hover))
            t_slam = float(hover_mate_info["t_slam"])
            t_end = float(hover_mate_info["t_end"])
            to_sq: str = hover_mate_info["to_sq"]
            king_sq: str | None = hover_mate_info.get("king_sq")

            # Anti-spoiler: keep camera wide during "Mate in one. Can you see it?" + thinking pause
            # so we never point at the mating square or piece before the answer is spoken.
            if hover_mate_info.get("has_question_pause") and t_cam_push > t0 + 0.15:
                raw_shots.append(
                    TimelineCamera(
                        t_start=round(max(0.0, t0 - 0.15), 3),
                        t_end=round(t_cam_push, 3),
                        preset="wide",
                        target_x=0.0,
                        target_z=0.0,
                        zoom=1.0,
                        yaw_deg=0.0,
                        pitch_deg=None,
                    )
                )

            mate_tx: float | None = None
            mate_tz: float | None = None
            if king_sq and SQUARE_RE.match(to_sq) and SQUARE_RE.match(king_sq):
                x1, z1 = square_to_world(to_sq, perspective)
                x2, z2 = square_to_world(king_sq, perspective)
                # Weight 65% toward the mated king since it tips away from the attacker (~1.3 sq length)
                mate_tx = round(max(-2.6, min(2.6, 0.35 * x1 + 0.65 * x2)), 3)
                mate_tz = round(max(-2.6, min(2.6, 0.35 * z1 + 0.65 * z2)), 3)

            raw_shots.append(
                TimelineCamera(
                    t_start=round(t_cam_push, 3),
                    t_end=round(t_slam, 3),
                    preset="hover_mate",
                    focus_sq=to_sq,
                    target_x=mate_tx,
                    target_z=mate_tz,
                    zoom=1.62,
                    pitch_deg=32.0,
                )
            )
            raw_shots.append(
                TimelineCamera(
                    t_start=round(t_slam, 3),
                    t_end=round(max(t1, t_end) + 3.5, 3),
                    preset="mate_low",
                    focus_sq=to_sq,
                    target_x=mate_tx,
                    target_z=mate_tz,
                    pitch_deg=24.0,
                    yaw_deg=12.0,
                )
            )
            continue

        shot_type = classify_beat_shot(
            beat=beat,
            beat_start_ply=beat_start_ply,
            has_check=has_check,
            has_mate=has_mate,
        )

        if shot_type == "checkmate_hero":
            raw_shots.append(
                TimelineCamera(
                    t_start=round(max(0.0, t0 - 0.15), 3),
                    t_end=round(t1 + 3.5, 3),
                    preset="mate_low",
                    focus_sq=focus_sq,
                    pitch_deg=24.0,
                    yaw_deg=12.0,
                )
            )
            continue

        if shot_type == "hover_mate":
            raw_shots.append(
                TimelineCamera(
                    t_start=round(max(0.0, t0 - 0.15), 3),
                    t_end=round(t1 + 0.20, 3),
                    preset="hover_mate",
                    focus_sq=focus_sq,
                    zoom=1.62,
                    pitch_deg=32.0,
                )
            )
            continue

        desired_zoom = SHOT_DESIRED_ZOOM[shot_type]
        tx, tz, safe_zoom = fit_zoom_for_squares(active_squares, perspective, desired_zoom)
        preset = _select_preset(shot_type, safe_zoom, beat.camera)

        raw_shots.append(
            TimelineCamera(
                t_start=round(max(0.0, t0 - 0.15), 3),
                t_end=round(t1 + 0.20, 3),
                preset=preset,
                focus_sq=focus_sq,
                target_x=tx,
                target_z=tz,
                zoom=safe_zoom,
                yaw_deg=0.0,
                pitch_deg=None,
            )
        )

    # Law 4: Shot Hold & Merge Hysteresis
    merged: list[TimelineCamera] = []
    for shot in raw_shots:
        if (
            merged
            and merged[-1].preset not in MATE_PRESETS
            and shot.preset not in MATE_PRESETS
        ):
            prev = merged[-1]
            px = prev.target_x if prev.target_x is not None else 0.0
            pz = prev.target_z if prev.target_z is not None else 0.0
            cx = shot.target_x if shot.target_x is not None else 0.0
            cz = shot.target_z if shot.target_z is not None else 0.0
            if (
                abs(px - cx) < 0.7
                and abs(pz - cz) < 0.7
                and abs(prev.zoom - shot.zoom) < 0.12
            ):
                prev.t_end = round(max(prev.t_end, shot.t_end), 3)
                continue
        merged.append(shot)

    # Ensure mate_low / hover_mate shots never leave stale t_end extending past a subsequent shot
    for i in range(len(merged) - 1):
        if merged[i].preset in MATE_PRESETS and merged[i].t_end > merged[i + 1].t_start:
            merged[i].t_end = round(max(merged[i].t_start, merged[i + 1].t_start), 3)

    return merged
