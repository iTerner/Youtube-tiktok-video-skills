"""Font files for every text layer, on Windows, macOS and Linux."""

from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

_WINDOWS = Path(r"C:\Windows\Fonts")
_MAC = Path("/System/Library/Fonts/Supplemental")
_LINUX = Path("/usr/share/fonts/truetype")


def _first(*paths: Path) -> Path:
    """First installed file. Without one, the first path, so the error names a real font."""
    return next((path for path in paths if path.exists()), paths[0])


IMPACT = _first(_WINDOWS / "impact.ttf", _MAC / "Impact.ttf", _LINUX / "msttcorefonts/Impact.ttf")
BLACK = _first(_WINDOWS / "seguibl.ttf", _WINDOWS / "ariblk.ttf", _MAC / "Arial Black.ttf", IMPACT)
BOLD = _first(_WINDOWS / "segoeuib.ttf", _WINDOWS / "arialbd.ttf", _MAC / "Arial Bold.ttf", IMPACT)
EMOJI = _first(
    _WINDOWS / "seguiemj.ttf",
    Path("/System/Library/Fonts/Apple Color Emoji.ttc"),
    _LINUX / "noto/NotoColorEmoji.ttf",
)
# Apple and Noto store emoji as pictures in fixed sizes. Segoe scales freely.
_EMOJI_BITMAP_SIZES = (160, 109)


@lru_cache(maxsize=64)
def load(path: Path, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(path), size)


@lru_cache(maxsize=64)
def emoji_image(text: str, size: int) -> Image.Image:
    """Color emoji ``size`` pixels high, without empty borders."""
    for native in (size, *_EMOJI_BITMAP_SIZES):
        try:
            font = load(EMOJI, native)
            break
        except OSError:
            continue
    else:
        raise OSError(f"No usable emoji size in {EMOJI}")
    canvas = Image.new("RGBA", (native * 2 * max(1, len(text)), native * 2), (0, 0, 0, 0))
    ImageDraw.Draw(canvas).text((native // 4, native // 4), text, font=font, embedded_color=True)
    glyph = canvas.crop(canvas.getbbox())
    return glyph.resize((max(1, round(glyph.width * size / glyph.height)), size), Image.Resampling.LANCZOS)
