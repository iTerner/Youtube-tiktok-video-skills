"""Shafts and floor lines. Two lanes match the frames shipped today."""

from new_idea_video_type import constants as C
from new_idea_video_type.race.rules import RaceError

SHAFT_TOP = 560
SHAFT_BOTTOM = 1560
SHAFT_RADIUS = 22
CAP_INSET = 12
CAP_H = 28
INNER_TOP = SHAFT_TOP + CAP_INSET + CAP_H + 6
INNER_BOTTOM = SHAFT_BOTTOM - CAP_INSET - CAP_H - 6
INNER_PAD_X = 14
RAIL_INSET = 10  # Inner edge of the thin neon stroke at 8 px.
FLOOR_INSET = 22
FLOOR_Y_FIRST = 880
FLOOR_Y_LAST = 1478

TITLE1_Y = 150
TITLE2_Y = 268
RULE_Y = 352
RULE_LINE_Y = 382
CHANCE_Y = 412
LABEL_Y = 468
DAMAGE_Y = 518
PROGRESS_Y = 1612
BAR_Y = 1654
WIN_Y = 1748
MARGIN_Y = 1824
PLACE_Y = 622

TWO_SHAFTS = ((70, SHAFT_TOP, 490, SHAFT_BOTTOM), (590, SHAFT_TOP, 1010, SHAFT_BOTTOM))


def shafts(n_lanes: int) -> tuple[tuple[int, int, int, int], ...]:
    if n_lanes == 2:
        return TWO_SHAFTS
    if n_lanes not in (3, 4):
        raise RaceError("lane count must be 2, 3, or 4")
    left, right = 70, 1010
    gap = 100 * 2 / n_lanes
    width = (right - left - (n_lanes - 1) * gap) / n_lanes
    boxes = []
    for index in range(n_lanes):
        x0 = round(left + index * (width + gap))
        x1 = right if index == n_lanes - 1 else round(left + index * (width + gap) + width)
        boxes.append((x0, SHAFT_TOP, x1, SHAFT_BOTTOM))
    return tuple(boxes)


def bar_segments(box: tuple[int, int, int, int], n_floors: int) -> tuple[int, int]:
    shaft_w = box[2] - box[0]
    gap = 6 if shaft_w >= 400 else 3
    seg = min(22, max(4, (shaft_w - 8 - (n_floors - 1) * gap) // n_floors))
    return seg, gap


def lane_rgb(color: str, number: int) -> tuple[int, int, int]:
    if color:
        return C.LANE_COLORS[color]
    return C.DEFAULT_LANE_COLORS[number - 1]


def lane_color_name(color: str, number: int) -> str:
    return color or next(name for name, rgb in C.LANE_COLORS.items() if rgb == lane_rgb(color, number))


def floor_y(floor_number: int, n_floors: int) -> int:
    span = max(n_floors - 1, 1)
    return int(round(FLOOR_Y_FIRST + (floor_number - 1) * (FLOOR_Y_LAST - FLOOR_Y_FIRST) / span))


def inner_box(box: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    return (box[0] + INNER_PAD_X, INNER_TOP, box[2] - INNER_PAD_X, INNER_BOTTOM)


def rail_box(box: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    return (box[0] + RAIL_INSET, INNER_TOP, box[2] - RAIL_INSET, INNER_BOTTOM)


def floor_span(box: tuple[int, int, int, int]) -> tuple[int, int]:
    return (box[0] + FLOOR_INSET, box[2] - FLOOR_INSET)


def center_x(box: tuple[int, int, int, int]) -> int:
    return (box[0] + box[2]) // 2


def center_frame() -> int:
    return C.WIDTH // 2


def bubble_y(n_lanes: int) -> int:
    """Where "pick a side" sits.

    Two lanes leave a gap between the names, and the line stays under the
    chance text. Three and four lanes put a name on that spot, so the prompt
    uses the chance line, above the names.
    """
    if n_lanes <= 2:
        return CHANCE_Y + 36
    return CHANCE_Y
