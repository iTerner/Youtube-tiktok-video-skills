"""Tests for studio_v3.thumbnails and studio_v3.packaging."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

from studio_v3.packaging import build_youtube_chapters, main as packaging_main, package_v3_pair
from studio_v3.thumbnails import (
    compose_long_thumbnail,
    compose_short_cover,
    generate_atmospheric_bg,
)


def _make_transparent_hero(path: Path, size: tuple[int, int] = (800, 600)) -> Path:
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    arr = np.zeros((size[1], size[0], 4), dtype=np.uint8)
    cy, cx = size[1] // 2, size[0] // 2
    yy, xx = np.ogrid[: size[1], : size[0]]
    mask = (xx - cx) ** 2 + (yy - cy) ** 2 <= 110 ** 2
    arr[mask] = (76, 201, 240, 255)
    Image.fromarray(arr, mode="RGBA").save(path)
    return path


def test_generate_atmospheric_bg_non_black_and_deterministic():
    bg1 = generate_atmospheric_bg(640, 360, accent_hex="#4CC9F0", secondary_hex="#B388FF", seed=42)
    bg2 = generate_atmospheric_bg(640, 360, accent_hex="#4CC9F0", secondary_hex="#B388FF", seed=42)
    bg3 = generate_atmospheric_bg(640, 360, accent_hex="#4CC9F0", secondary_hex="#B388FF", seed=99)

    assert bg1.size == (640, 360)
    assert bg1.mode == "RGB"
    arr1 = np.array(bg1, dtype=np.float32)
    arr2 = np.array(bg2, dtype=np.float32)
    arr3 = np.array(bg3, dtype=np.float32)

    # Rich non-flat-black luminosity across corners and canvas
    assert float(arr1.mean()) > 15.0
    assert sum(bg1.getpixel((32, 32))) > 15
    assert np.array_equal(arr1, arr2)
    assert not np.array_equal(arr1, arr3)


def test_3layer_atmospheric_thumbnail_and_cover(tmp_path: Path):
    hero = _make_transparent_hero(tmp_path / "hero.png")

    t_out = compose_long_thumbnail(hero, tmp_path / "thumb_A.png", "IMPOSSIBLE? | = -1/12")
    c_out = compose_short_cover(hero, tmp_path / "cover_A.png", "WHY PRIMES | LINE UP")

    t_img = Image.open(t_out)
    c_img = Image.open(c_out)
    assert t_img.size == (1280, 720)
    assert c_img.size == (1080, 1920)
    assert t_img.mode == "RGB"
    assert c_img.mode == "RGB"

    # Atmospheric background is NOT flat black
    assert sum(t_img.getpixel((64, 64))) > 8
    assert sum(c_img.getpixel((64, 64))) > 8

    # Verify gold accent pixels from line-2 headline exist inside TikTok 3:4 safe band (y=240..1680)
    # and around y=480 on the short cover
    c_arr = np.array(c_img, dtype=np.int16)
    gold_mask = (c_arr[:, :, 0] > 220) & (c_arr[:, :, 1] > 175) & (c_arr[:, :, 2] < 130)
    gold_ys = np.where(gold_mask)[0]
    assert len(gold_ys) > 50
    assert int(gold_ys.min()) >= 240
    assert int(gold_ys.max()) <= 720


def test_thumbnail_supports_custom_bg_and_opaque_hero(tmp_path: Path):
    custom_bg = tmp_path / "bg.png"
    Image.new("RGB", (640, 360), (24, 52, 110)).save(custom_bg)
    opaque_hero = tmp_path / "opaque.png"
    Image.new("RGB", (800, 450), (12, 20, 38)).save(opaque_hero)

    out = compose_long_thumbnail(
        opaque_hero,
        tmp_path / "opaque_thumb.png",
        "89.4° APART",
        bg_image=custom_bg,
    )
    img = Image.open(out)
    assert img.size == (1280, 720)
    assert sum(img.getpixel((40, 40))) > 15


def test_build_youtube_chapters_spacing_and_minimum(tmp_path: Path):
    beats = [
        {"id": "b1", "start": 0.0, "end": 18.0, "unit_title": "Cold Open"},
        {"id": "b2", "start": 18.0, "end": 30.0, "unit_title": "Cold Open"},  # duplicate title
        {"id": "b3", "start": 30.0, "end": 36.0, "unit_title": "The Bottleneck"},
        {"id": "b4", "start": 36.0, "end": 95.0, "unit_title": "Too Close To Previous"},  # < 10s gap
        {"id": "b5", "start": 95.0, "end": 210.0, "unit_title": "Pentagon Packing"},
        {"id": "b6", "start": 210.0, "end": 340.0, "unit_title": "High-Dimensional Miracle"},
    ]
    beats_path = tmp_path / "beats.json"
    beats_path.write_text(json.dumps(beats), encoding="utf-8")

    chapters = build_youtube_chapters(beats_path)
    lines = chapters.splitlines()
    assert lines == [
        "00:00 Cold Open",
        "00:30 The Bottleneck",
        "01:35 Pentagon Packing",
        "03:30 High-Dimensional Miracle",
    ]

    # Fewer than 3 chapters returns empty string
    short_beats_path = tmp_path / "short_beats.json"
    short_beats_path.write_text(json.dumps({"beats": beats[:3]}), encoding="utf-8")
    assert build_youtube_chapters(short_beats_path) == ""


def test_package_v3_pair_creates_bundle_chapters_and_cli(tmp_path: Path):
    short_mp4 = tmp_path / "short.mp4"
    long_mp4 = tmp_path / "long.mp4"
    short_mp4.write_bytes(b"dummy-short-mp4")
    long_mp4.write_bytes(b"dummy-long-mp4")

    hero = _make_transparent_hero(tmp_path / "hero.png")
    thumb_a = compose_long_thumbnail(hero, tmp_path / "thumb_A.png", "10,000 IDEAS | IN 100 NEURONS")
    thumb_b = compose_long_thumbnail(hero, tmp_path / "thumb_B.png", "89.4° APART", seed=7)
    cover_a = compose_short_cover(hero, tmp_path / "cover_A.png", "10,000 IDEAS | 100 NEURONS")
    cover_b = compose_short_cover(hero, tmp_path / "cover_B.png", "89.4° APART", seed=9)

    beats_json = tmp_path / "beats.json"
    beats_json.write_text(
        json.dumps([
            {"id": "b1", "start": 0.0, "end": 45.0, "unit_title": "The Polysemantic Mystery"},
            {"id": "b2", "start": 45.0, "end": 180.0, "unit_title": "Pentagons in 2D"},
            {"id": "b3", "start": 180.0, "end": 420.0, "unit_title": "Almost-Orthogonal High Dimensions"},
            {"id": "b4", "start": 420.0, "end": 540.0, "unit_title": "Sparse Autoencoders"},
        ]),
        encoding="utf-8",
    )

    captions_json = tmp_path / "captions.json"
    captions_json.write_text(
        json.dumps({
            "long": {
                "title": "How AI Cheats Geometry to Store Millions of Facts",
                "title_b": "The Strange High-Dimensional Trick Inside Every LLM",
                "description": "Why a single neural network layer can store far more concepts than it has neurons.",
            },
            "short": {
                "tiktok_title": "How 100 neurons store 10,000 ideas #ai #math #machinelearning",
                "youtube_shorts_title": "How 100 Neurons Store 10,000 Ideas",
                "youtube_shorts_description": "Superposition lets neural networks pack concepts into almost-orthogonal directions.",
            },
        }),
        encoding="utf-8",
    )

    long_meta = tmp_path / "long_meta.json"
    long_meta.write_text(
        json.dumps({
            "tags": ["neural networks", "superposition", "linear algebra", "3blue1brown"],
            "firstComment": "Which high-dimensional geometry paradox surprised you most?",
        }),
        encoding="utf-8",
    )

    base_dir = tmp_path / "bundles"
    summary = package_v3_pair(
        base_dir=base_dir,
        slug="01_llm_superposition_polytopes",
        short_mp4=short_mp4,
        long_mp4=long_mp4,
        captions_json=captions_json,
        long_beats_json=beats_json,
        short_cover=cover_a,
        long_thumb=thumb_a,
        variant_b_thumb=thumb_b,
        variant_b_cover=cover_b,
        long_meta=long_meta,
        stamp="2026-12-14_15-00",
        label="single video",
        accounts_shorts="chat.ai",
        accounts_long="chat.ai",
        validate_streams=False,
    )

    root = Path(summary["root"])
    assert root == base_dir / "2026-12-14_15-00_single video"
    assert (root / "shorts" / "01_llm_superposition_polytopes.mp4").is_file()
    assert (root / "shorts" / "01_llm_superposition_polytopes.docx").is_file()
    assert (root / "shorts" / "01_llm_superposition_polytopes_cover.png").is_file()
    assert (root / "long_videos" / "01_llm_superposition_polytopes.mp4").is_file()
    assert (root / "long_videos" / "01_llm_superposition_polytopes.docx").is_file()
    assert (root / "long_videos" / "01_llm_superposition_polytopes_thumb.png").is_file()
    assert (root / "long_videos" / "01_llm_superposition_polytopes.meta.json").is_file()
    assert (root / "publishing" / "01_llm_superposition_polytopes_thumb_B.png").is_file()
    assert (root / "publishing" / "01_llm_superposition_polytopes_cover_B.png").is_file()
    assert (root / "publishing" / "platform_copy.txt").is_file()

    # Verify multi-line <w:br/> YouTube chapters are preserved inside long .docx
    with zipfile.ZipFile(root / "long_videos" / "01_llm_superposition_polytopes.docx", "r") as zf:
        doc_xml = zf.read("word/document.xml").decode("utf-8")
    assert "00:00 The Polysemantic Mystery" in doc_xml
    assert "03:00 Almost-Orthogonal High Dimensions" in doc_xml
    assert "<w:br" in doc_xml

    # Verify platform_copy.txt and Zernio upload_cli
    platform_copy = (root / "publishing" / "platform_copy.txt").read_text(encoding="utf-8")
    assert "The Strange High-Dimensional Trick Inside Every LLM" in platform_copy
    assert "00:45 Pentagons in 2D" in platform_copy
    assert summary["bundle_counts"] == {"shorts": 1, "long_videos": 1}
    assert "AI-video-content\\upload_videos.py" in summary["upload_cli"]
    assert "--accounts-shorts chat.ai --accounts-long chat.ai" in summary["upload_cli"]

    # Verify CLI entry point with --no-validate
    rc = packaging_main([
        "--base-dir", str(tmp_path / "cli_bundles"),
        "--slug", "01_cli_test",
        "--short-mp4", str(short_mp4),
        "--long-mp4", str(long_mp4),
        "--captions-json", str(captions_json),
        "--long-beats-json", str(beats_json),
        "--stamp", "2026-12-14_16-00",
        "--no-validate",
    ])
    assert rc == 0
    assert (tmp_path / "cli_bundles" / "2026-12-14_16-00_single video" / "long_videos" / "01_cli_test.docx").is_file()
