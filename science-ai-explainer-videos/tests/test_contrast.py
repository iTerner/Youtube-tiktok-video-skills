"""Tests for WCAG 2.1 contrast math and studio_config palette accessibility."""

from studio_v3.config import load_config
from studio_v3.contrast import (
    BACKDROP_PEAK_HEX,
    MIN_SHAPE_CONTRAST,
    MIN_TEXT_CONTRAST,
    contrast_ratio,
    ensure_contrast,
)


def test_contrast_math_and_palette_accessibility():
    assert contrast_ratio("#FFFFFF", "#000000") > 20.5
    assert contrast_ratio("#3A4252", BACKDROP_PEAK_HEX) < 2.5
    assert contrast_ratio("#F0F4FA", BACKDROP_PEAK_HEX, opacity=0.35) < MIN_TEXT_CONTRAST

    lifted = ensure_contrast("#3A4252", BACKDROP_PEAK_HEX, min_ratio=MIN_TEXT_CONTRAST)
    assert contrast_ratio(lifted, BACKDROP_PEAK_HEX) >= MIN_TEXT_CONTRAST

    cfg = load_config()
    text_tokens = (
        "white",
        "text",
        "cyan",
        "blue",
        "gold",
        "yellow",
        "coral",
        "red",
        "mint",
        "green",
        "violet",
        "pink",
        "slate",
    )
    for token in text_tokens:
        ratio = contrast_ratio(cfg.color(token), BACKDROP_PEAK_HEX)
        assert ratio >= MIN_TEXT_CONTRAST, f"{token}={cfg.color(token)} contrast={ratio:.2f}"

    grey_ratio = contrast_ratio(cfg.color("grey_dark"), BACKDROP_PEAK_HEX)
    assert grey_ratio >= MIN_SHAPE_CONTRAST, f"grey_dark contrast={grey_ratio:.2f}"
