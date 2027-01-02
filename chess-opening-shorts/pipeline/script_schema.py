from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field

ThemeName = Literal[
    "steel_blue",
    "olive_classic",
    "lavender_purple",
    "forest_wood",
    "walnut_terracotta",
]
Perspective = Literal["white", "black"]
BannerColor = Literal["yellow", "red", "green", "blue", "mystery"]
BannerSlot = Literal["top", "board"]
CameraPreset = Literal["wide", "zoom_kingside", "zoom_queenside", "zoom_center", "hover_mate", "mate_low"]
ShotType = Literal["establish", "sacrifice_focus", "king_hunt", "hover_mate", "checkmate_hero"]
ClaimType = Literal["mate", "win_queen", "win_rook", "win_piece", "crushing_attack"]
BadgeSymbol = Literal["!!", "!", "??", "?", "!?"]
VideoStyle = Literal["serious", "humor"]


class TrapEntry(BaseModel):
    id: str = Field(min_length=2)
    name: str = Field(min_length=2)
    perspective: Perspective
    pgn_main: str = Field(min_length=4)
    rewind_from_ply: int | None = None
    pgn_sideline: str | None = None
    claim_type: ClaimType
    style: VideoStyle = "serious"
    target_elo_stat: str = "About 1 in 3 players under 1000 fall for it."
    tags: list[str] = Field(default_factory=list)
    refutation_note: str = ""
    popularity: int = Field(default=5, ge=1, le=10)


class BannerSpec(BaseModel):
    text: str = Field(min_length=1, max_length=48)
    color: BannerColor = "yellow"
    slot: BannerSlot = "top"
    blanks: int = Field(default=0, ge=0, le=16)


class BeatSpec(BaseModel):
    say: str = Field(min_length=1)
    moves: list[str] = Field(default_factory=list)
    arrows: list[tuple[str, str, str] | tuple[str, str, str, str]] = Field(default_factory=list)
    highlight_red: list[str] = Field(default_factory=list)
    banner: BannerSpec | None = None
    camera: CameraPreset | None = None
    shot_type: ShotType | None = None
    rewind_plies: int = Field(default=0, ge=0, le=20)
    rewind_to_ply: int | None = Field(default=None, ge=0)
    hover_mate: bool = False
    question_pause_s: float | None = Field(default=None, ge=0.0, le=2.5)
    move_badges: dict[str, BadgeSymbol] = Field(default_factory=dict)


class PostMetadata(BaseModel):
    tiktok_title: str = Field(min_length=5, max_length=90)
    tiktok_description: str = Field(min_length=20, max_length=2200)
    youtube_title: str = Field(min_length=5, max_length=100)
    youtube_description: str = Field(min_length=20, max_length=5000)
    hashtags: list[str] = Field(min_length=3, max_length=10)


class ScriptDoc(BaseModel):
    trap_id: str
    theme: ThemeName = "steel_blue"
    perspective: Perspective = "white"
    style: VideoStyle = "serious"
    hook: str = Field(min_length=5)
    hook_moves: list[str] = Field(default_factory=list)
    beats: list[BeatSpec] = Field(min_length=2)
    caveat: str = ""
    cta: str = "Follow for a new trap every day."
    keywords: dict[Literal["yellow", "red", "green"], list[str]] = Field(
        default_factory=lambda: {"yellow": [], "red": [], "green": []}
    )
    post: PostMetadata


class TimelineMove(BaseModel):
    t_cue: float
    t_start: float
    t_end: float
    san: str
    uci: str
    from_sq: str
    to_sq: str
    piece: str
    color: Perspective
    is_knight: bool = False
    is_capture: bool = False
    captured_piece: str | None = None
    captured_color: Perspective | None = None
    promotion: str | None = None
    is_check: bool = False
    is_mate: bool = False
    check_king_sq: str | None = None
    check_attacker_sqs: list[str] = Field(default_factory=list)
    hover_mate: bool = False
    t_hover_start: float | None = None
    is_rewind: bool = False
    rewind_steps: list[dict] = Field(default_factory=list)
    fen_after: str


class TimelineCaption(BaseModel):
    t_start: float
    t_end: float
    words: list[dict[str, str]]  # [{"text": "Queen", "color": "yellow"}, ...]


class TimelineBanner(BaseModel):
    t_start: float
    t_end: float
    text: str
    color: BannerColor
    slot: BannerSlot
    blanks: int = 0


class TimelineBadge(BaseModel):
    t_start: float
    t_end: float
    sq: str
    symbol: BadgeSymbol


class TimelineCamera(BaseModel):
    t_start: float
    t_end: float
    preset: CameraPreset
    focus_sq: str | None = None
    target_x: float | None = None
    target_z: float | None = None
    zoom: float = 1.0
    yaw_deg: float = 0.0
    pitch_deg: float | None = None


class TimelineSfx(BaseModel):
    t: float
    kind: Literal["move", "capture", "check", "banner", "rewind", "mate_boom", "brilliant", "blunder"]
    gain: float = 1.0


class TimelineDoc(BaseModel):
    duration: float
    fps: int = 60
    theme: ThemeName
    perspective: Perspective
    initial_fen: str
    moves: list[TimelineMove]
    arrows: list[dict] = Field(default_factory=list)
    red_highlights: list[dict] = Field(default_factory=list)
    badges: list[TimelineBadge] = Field(default_factory=list)
    cameras: list[TimelineCamera] = Field(default_factory=list)
    captions: list[TimelineCaption] = Field(default_factory=list)
    banners: list[TimelineBanner] = Field(default_factory=list)
    sfx: list[TimelineSfx] = Field(default_factory=list)
    endcard_start: float
    endcard_cta: str = "FOLLOW FOR A NEW TRAP EVERY DAY"
    endcard_handle: str = ""
