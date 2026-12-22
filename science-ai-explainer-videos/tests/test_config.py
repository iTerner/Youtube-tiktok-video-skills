"""Tests for studio_v3.config."""

from studio_v3.config import StudioConfig, load_config


def test_load_default_config():
    cfg = load_config()
    assert isinstance(cfg, StudioConfig)
    assert cfg.short.width == 1080 and cfg.short.height == 1920 and cfg.short.fps == 60
    assert cfg.long.width == 1920 and cfg.long.height == 1080 and cfg.long.fps == 60
    assert cfg.short.min_s >= 60.5
    assert cfg.long.min_s == 240.0 and cfg.long.max_s == 1500.0
    assert cfg.voice.provider in ("edge", "kokoro")
    assert cfg.color("cyan") == "#4CC9F0"
    assert cfg.color("gold") == "#FFD166"
    assert cfg.color("#123456") == "#123456"
    assert cfg.safe_zone.bottom == 1520
    assert cfg.safe_zone.right_rail_x == 910
    assert cfg.safe_zone.caption_y == 1390
