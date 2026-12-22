"""WCAG 2.1 contrast and visibility utilities for 3Blue1Brown Pair Studio v3."""

from __future__ import annotations

# Brightest center ring of the radial-obsidian backdrop (#040712 -> #09132B).
# Checking against this worst-case peak guarantees legibility across the entire frame.
BACKDROP_PEAK_HEX = "#09132B"
MIN_TEXT_CONTRAST = 4.5
MIN_SHAPE_CONTRAST = 2.8


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    """Convert `#RGB` or `#RRGGBB` hex string into `(r, g, b)` integers 0..255."""
    s = str(hex_color or "").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) < 6:
        raise ValueError(f"Invalid hex color: {hex_color!r}")
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)


def rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    """Convert `(r, g, b)` 0..255 integers into uppercase `#RRGGBB`."""
    r, g, b = (max(0, min(255, int(round(c)))) for c in rgb)
    return f"#{r:02X}{g:02X}{b:02X}"


def blend_over(fg_hex: str, bg_hex: str, opacity: float) -> str:
    """Alpha-composite `fg_hex` at `opacity` (0..1) over opaque `bg_hex`."""
    a = max(0.0, min(1.0, float(opacity)))
    fr, fg, fb = hex_to_rgb(fg_hex)
    br, bg, bb = hex_to_rgb(bg_hex)
    return rgb_to_hex(
        (
            round(fr * a + br * (1.0 - a)),
            round(fg * a + bg * (1.0 - a)),
            round(fb * a + bb * (1.0 - a)),
        )
    )


def _channel_linear(val_8bit: int) -> float:
    srgb = max(0.0, min(1.0, val_8bit / 255.0))
    return srgb / 12.92 if srgb <= 0.03928 else ((srgb + 0.055) / 1.055) ** 2.4


def relative_luminance(hex_color: str) -> float:
    """Return WCAG 2.1 relative luminance in `[0.0, 1.0]`."""
    r, g, b = hex_to_rgb(hex_color)
    return 0.2126 * _channel_linear(r) + 0.7152 * _channel_linear(g) + 0.0722 * _channel_linear(b)


def contrast_ratio(
    fg_hex: str,
    bg_hex: str = BACKDROP_PEAK_HEX,
    opacity: float = 1.0,
) -> float:
    """Return alpha-blended WCAG 2.1 contrast ratio (`1.0`..`21.0`) of `fg_hex` over `bg_hex`."""
    eff_fg = blend_over(fg_hex, bg_hex, opacity) if float(opacity) < 0.999 else fg_hex
    l1 = relative_luminance(eff_fg)
    l2 = relative_luminance(bg_hex)
    lighter, darker = (l1, l2) if l1 >= l2 else (l2, l1)
    return (lighter + 0.05) / (darker + 0.05)


def ensure_contrast(
    fg_hex: str,
    bg_hex: str = BACKDROP_PEAK_HEX,
    min_ratio: float = MIN_TEXT_CONTRAST,
    opacity: float = 1.0,
) -> str:
    """Lift `fg_hex` smoothly toward white until its contrast over `bg_hex` meets `min_ratio`."""
    if contrast_ratio(fg_hex, bg_hex, opacity=opacity) >= min_ratio:
        return rgb_to_hex(hex_to_rgb(fg_hex))
    fr, fg, fb = hex_to_rgb(fg_hex)
    lo, hi = 0.0, 1.0
    best = "#FFFFFF"
    for _ in range(18):
        mid = 0.5 * (lo + hi)
        cand = rgb_to_hex(
            (
                round(fr + (255 - fr) * mid),
                round(fg + (255 - fg) * mid),
                round(fb + (255 - fb) * mid),
            )
        )
        if contrast_ratio(cand, bg_hex, opacity=opacity) >= min_ratio:
            best = cand
            hi = mid
        else:
            lo = mid
    return best
