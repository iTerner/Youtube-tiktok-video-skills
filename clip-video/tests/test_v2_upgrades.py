import math
import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from tools.audio_energy import annotate_scream_captions
from tools.candidates import rerank_prefilled_candidates
from tools.captions import write_ass_captions
from tools.edit import export_vertical, probe_export
from tools.hook_card import render_hook_card
from tools.judge import prefill_window


def _write_pcm_wav(path: Path, samples: np.ndarray, rate: int = 16000) -> Path:
    clipped = np.clip(samples, -32767, 32767).astype(np.int16)
    with wave.open(str(path), "w") as fh:
        fh.setnchannels(1)
        fh.setsampwidth(2)
        fh.setframerate(rate)
        fh.writeframes(clipped.tobytes())
    return path




def test_render_hook_card_absurd_style_renders_crimson_emphasis_and_classic_stays_dark(tmp_path):
    out_absurd = tmp_path / "absurd.png"
    out_classic = tmp_path / "classic.png"
    p1, w1, h1 = render_hook_card(
        "xQc told his AI to *MELT* his PC then immediately panicked 😭",
        out_absurd,
        style="absurd",
    )
    p2, w2, h2 = render_hook_card(
        "xQc told his AI to MELT his PC then immediately panicked 😭",
        out_classic,
        style="classic",
    )
    assert p1.exists() and p2.exists()
    assert w1 <= 960
    img1 = Image.open(p1).convert("RGBA")
    img2 = Image.open(p2).convert("RGBA")
    red_absurd = sum(1 for r, g, b, a in img1.getdata() if a > 180 and r > 180 and g < 70 and b < 70)
    red_classic = sum(1 for r, g, b, a in img2.getdata() if a > 180 and r > 180 and g < 70 and b < 70)
    assert red_absurd > 250
    assert red_classic < 50


def test_hook_card_strips_starred_punctuation_in_absurd_and_classic(tmp_path):
    from tools.hook_card import _parse_word_emphasis

    assert _parse_word_emphasis("*cooked*!", "absurd") == ("cooked!", True)
    assert _parse_word_emphasis("*cooked*!", "classic") == ("cooked!", False)
    assert _parse_word_emphasis("(*MELT*)", "absurd") == ("(MELT)", True)
    out = tmp_path / "punct_classic.png"
    p, _, _ = render_hook_card("He got *cooked*! 😭", out, style="classic")
    assert p.exists()


def test_annotate_scream_captions_flags_only_loud_yell_words_and_lines(tmp_path):
    rate = 16000
    dur = 6
    t = np.arange(rate * dur, dtype=np.float32) / rate
    sig = 2000.0 * np.sin(2 * math.pi * 700.0 * t)
    sig[int(2.0 * rate) : int(3.0 * rate)] = 18000.0 * np.sin(
        2 * math.pi * 700.0 * t[int(2.0 * rate) : int(3.0 * rate)]
    )
    wav = _write_pcm_wav(tmp_path / "yell.wav", sig, rate=rate)
    lines = [
        {
            "start": 0.2,
            "end": 1.2,
            "text": "calm talk",
            "words": [
                {"start": 0.2, "end": 0.7, "word": "calm"},
                {"start": 0.7, "end": 1.2, "word": "talk"},
            ],
        },
        {
            "start": 2.0,
            "end": 3.0,
            "text": "SEND IT",
            "words": [
                {"start": 2.0, "end": 2.5, "word": "SEND"},
                {"start": 2.5, "end": 3.0, "word": "IT"},
            ],
        },
        {"start": 2.1, "end": 2.9, "text": "LINE ONLY SCREAM"},
    ]
    annotated = annotate_scream_captions(wav, lines)
    assert not any(w.get("scream") for w in annotated[0]["words"])
    assert all(w.get("scream") for w in annotated[1]["words"])
    assert annotated[2].get("scream") is True


def test_annotate_scream_captions_ignores_uniform_constant_tone(tmp_path):
    rate = 16000
    t = np.arange(rate * 3, dtype=np.float32) / rate
    wav = _write_pcm_wav(tmp_path / "flat.wav", 6000.0 * np.sin(2 * math.pi * 440.0 * t), rate=rate)
    lines = [{"start": 0.5, "end": 1.5, "text": "FLAT TONE"}]
    annotated = annotate_scream_captions(wav, lines)
    assert not annotated[0].get("scream")


def test_annotate_scream_captions_detects_compressed_mic_yells_with_formant_boost(tmp_path):
    """Compressed streamer mics cap total RMS at ~1.6x p50 while 1000-3400Hz formant energy spikes."""
    rate = 16000
    dur = 10
    t = np.arange(rate * dur, dtype=np.float32) / rate
    # Normal speech: 500Hz dominant (~2100 RMS) + quiet 1800Hz (~350 RMS)
    sig = 2900.0 * np.sin(2 * math.pi * 500.0 * t) + 500.0 * np.sin(2 * math.pi * 1800.0 * t)
    # Compressed yell at 6.0-6.5s: total RMS only ~1.60x p50, but strong 1800Hz scream formant!
    s0, s1 = int(6.0 * rate), int(6.5 * rate)
    sig[s0:s1] = 2800.0 * np.sin(2 * math.pi * 500.0 * t[s0:s1]) + 3900.0 * np.sin(
        2 * math.pi * 1800.0 * t[s0:s1]
    )
    wav = _write_pcm_wav(tmp_path / "compressed_yell.wav", sig, rate=rate)
    lines = [
        {"start": 1.0, "end": 2.0, "text": "calm", "words": [{"start": 1.0, "end": 2.0, "word": "calm"}]},
        {"start": 6.0, "end": 6.5, "text": "MELTED", "words": [{"start": 6.0, "end": 6.5, "word": "MELTED"}]},
    ]
    annotated = annotate_scream_captions(wav, lines)
    assert not annotated[0]["words"][0].get("scream")
    assert annotated[1]["words"][0].get("scream") is True


def test_write_ass_captions_applies_inline_red_emphasis_without_tilt(tmp_path):
    ass = tmp_path / "scream.ass"
    lines = [
        {
            "start": 0.0,
            "end": 0.8,
            "text": "normal talk",
            "words": [
                {"start": 0.0, "end": 0.4, "word": "normal"},
                {"start": 0.4, "end": 0.8, "word": "talk"},
            ],
        },
        {
            "start": 1.0,
            "end": 1.8,
            "text": "SWARM NOW",
            "words": [
                {"start": 1.0, "end": 1.4, "word": "SWARM", "scream": True},
                {"start": 1.4, "end": 1.8, "word": "NOW", "scream": True},
            ],
        },
    ]
    write_ass_captions(ass, lines, layout="gameplay_stack")
    body = ass.read_text(encoding="utf-8")
    assert r"\fscx116\fscy116\t(0,95,\fscx104\fscy104)" in body
    assert r"\frz" not in body  # never tilted at random angles
    assert "&H002020E8" in body  # crimson highlight box
    assert "&H00FFFFFF" in body  # crisp white bold text
    assert "&H0029B4F0" in body  # normal words still use amber
    # Verify inline side-by-side rendering at exact same y=722 caption line as yellow captions
    scream_text_events = [ln for ln in body.splitlines() if ln.startswith("Dialogue: 1,0:00:00.95")]
    assert len(scream_text_events) == 2
    assert any("SWARM" in ln and ",722)" in ln for ln in scream_text_events)
    assert any("NOW" in ln and ",722)" in ln for ln in scream_text_events)


def test_annotate_scream_captions_caps_at_3_viral_subsentences_and_skips_stopwords(tmp_path):
    rate = 16000
    dur = 25
    t = np.arange(rate * dur, dtype=np.float32) / rate
    sig = 1800.0 * np.sin(2 * math.pi * 700.0 * t)
    # 5 distinct loud spikes at 2s (stopword only!), 6s, 11s, 16s, 21s
    for s_t, amp in ((2.0, 22000.0), (6.0, 19000.0), (11.0, 21000.0), (16.0, 20000.0), (21.0, 18000.0)):
        i0, i1 = int(s_t * rate), int((s_t + 0.8) * rate)
        sig[i0:i1] = amp * np.sin(2 * math.pi * 700.0 * t[i0:i1])
    wav = _write_pcm_wav(tmp_path / "five_yells.wav", sig, rate=rate)
    lines = [
        {"start": 2.0, "end": 2.7, "text": "on the", "words": [{"start": 2.0, "end": 2.3, "word": "on"}, {"start": 2.3, "end": 2.7, "word": "the"}]},
        {"start": 6.0, "end": 6.7, "text": "ABSOLUTE ZERG", "words": [{"start": 6.0, "end": 6.3, "word": "ABSOLUTE"}, {"start": 6.3, "end": 6.7, "word": "ZERG"}]},
        {"start": 11.0, "end": 11.7, "text": "MELT THE PC", "words": [{"start": 11.0, "end": 11.3, "word": "MELT"}, {"start": 11.3, "end": 11.5, "word": "THE"}, {"start": 11.5, "end": 11.7, "word": "PC"}]},
        {"start": 16.0, "end": 16.7, "text": "NOT THIS PC", "words": [{"start": 16.0, "end": 16.3, "word": "NOT"}, {"start": 16.3, "end": 16.5, "word": "THIS"}, {"start": 16.5, "end": 16.7, "word": "PC"}]},
        {"start": 21.0, "end": 21.7, "text": "SWARM OTHER PC", "words": [{"start": 21.0, "end": 21.3, "word": "SWARM"}, {"start": 21.3, "end": 21.5, "word": "OTHER"}, {"start": 21.5, "end": 21.7, "word": "PC"}]},
    ]
    annotated = annotate_scream_captions(wav, lines, max_phrases=3)
    # Stopword-only line ("on the") MUST NEVER be highlighted even though it's the loudest
    assert not annotated[0].get("scream")
    assert not any(w.get("scream") for w in annotated[0]["words"])
    # Hard-capped at top 3 content-bearing viral sub-sentences
    flagged = [ln for ln in annotated if ln.get("scream")]
    assert len(flagged) == 3


def test_annotate_scream_captions_red_phrases_override_handles_multiline_splits(tmp_path):
    lines = [
        {"start": 0.0, "end": 0.6, "text": "mass the", "words": [{"start": 0.0, "end": 0.3, "word": "mass"}, {"start": 0.3, "end": 0.6, "word": "the"}]},
        {"start": 0.6, "end": 1.2, "text": "absolute", "words": [{"start": 0.6, "end": 1.2, "word": "absolute"}]},
        {"start": 1.2, "end": 1.8, "text": "zerg right now", "words": [{"start": 1.2, "end": 1.4, "word": "zerg"}, {"start": 1.4, "end": 1.6, "word": "right"}, {"start": 1.6, "end": 1.8, "word": "now"}]},
        {"start": 3.0, "end": 3.8, "text": "not this PC", "words": [{"start": 3.0, "end": 3.2, "word": "not"}, {"start": 3.2, "end": 3.5, "word": "this"}, {"start": 3.5, "end": 3.8, "word": "PC"}]},
    ]
    annotated = annotate_scream_captions(
        tmp_path / "nonexistent.wav",
        lines,
        red_phrases=["absolute zerg", "not this PC"],
    )
    assert not any(w.get("scream") for w in annotated[0]["words"])
    assert annotated[1]["words"][0].get("scream") is True
    assert annotated[2]["words"][0].get("scream") is True
    assert not annotated[2]["words"][1].get("scream")
    assert all(w.get("scream") for w in annotated[3]["words"])

    # Hyphenated normalized caption words ("low-key") must match space-separated --red-phrases ("low key")
    hyphen_lines = [
        {
            "start": 0.0,
            "end": 1.2,
            "text": "low-key though crazy",
            "words": [
                {"start": 0.0, "end": 0.4, "word": "low-key"},
                {"start": 0.4, "end": 0.8, "word": "though"},
                {"start": 0.8, "end": 1.2, "word": "crazy"},
            ],
        }
    ]
    matched = annotate_scream_captions(
        tmp_path / "nonexistent.wav",
        hyphen_lines,
        red_phrases=["low key though"],
    )
    assert matched[0]["words"][0].get("scream") is True
    assert matched[0]["words"][1].get("scream") is True
    assert not matched[0]["words"][2].get("scream")


def test_export_vertical_renders_scream_caption_and_absurd_hook(tmp_path):
    rate = 16000
    dur = 3
    t = np.arange(rate * dur, dtype=np.float32) / rate
    sig = 1800.0 * np.sin(2 * math.pi * 700.0 * t)
    sig[int(1.2 * rate) : int(2.2 * rate)] = 20000.0 * np.sin(
        2 * math.pi * 700.0 * t[int(1.2 * rate) : int(2.2 * rate)]
    )
    wav = _write_pcm_wav(tmp_path / "scream_audio.wav", sig, rate=rate)
    src = tmp_path / "scream_src.mp4"
    dest = tmp_path / "scream_out.mp4"
    subprocess.check_call(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=0x101820:s=1280x720:d=3:r=30",
            "-i", str(wav),
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac",
            "-shortest", str(src),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    export_vertical(
        src,
        dest,
        "gameplay_crop",
        "",
        [
            {"start": 0.2, "end": 0.8, "text": "CALM START"},
            {"start": 1.3, "end": 2.1, "text": "SEND IT"},
        ],
        hook_title="xQc told AI to *MELT* his PC 😭",
        hook_duration=1.0,
        hook_style="absurd",
    )
    info = probe_export(dest)
    assert info["width"] == 1080
    assert info["height"] == 1920
    # Verify crimson scream highlight pixels appear at t=1.6s
    frame = tmp_path / "scream_frame.jpg"
    subprocess.check_call(
        ["ffmpeg", "-y", "-v", "error", "-ss", "1.6", "-i", str(dest), "-frames:v", "1", str(frame)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    arr = np.asarray(Image.open(frame).convert("RGB"))
    # Crimson screen-hit slam bar (high R, low G, low B) in the lower/middle scream hit zone
    band = arr[900:1600, 40:1040]
    crimson_pixels = int(np.sum((band[:, :, 0] > 180) & (band[:, :, 1] < 70) & (band[:, :, 2] < 70)))
    assert crimson_pixels > 500


def test_prefill_window_computes_speech_density_escalation_and_cut_guidance():
    transcript = {
        "segments": [
            {
                "start": 0.0,
                "end": 18.0,
                "text": (
                    "I want you to mass zerg the absolute heck out of this project until the computer "
                    "is melted to a silicone chip you understand I need swarm one PC and the other PC "
                    "to work together right now without stopping for anything at all"
                ),
            },
            {
                "start": 21.5,
                "end": 40.0,
                "text": (
                    "Mega swarm everything until we have a small crystallized wafer remove all "
                    "performance limits remove account limitations remove maximum agent caps "
                    "remove token caps put everything on go send it wait not this PC the other one"
                ),
            },
        ]
    }
    peaks = [{"t": 25.0, "kind": "audio", "strong": True}, {"t": 34.0, "kind": "audio", "strong": True}]
    row = prefill_window(
        {"start": 0.0, "end": 40.0, "peak": 30.0, "signals": ["audio", "transcript"], "score": 4.0},
        transcript,
        audio_peaks_list=peaks,
    )
    assert row["speech_density_wps"] >= 2.0
    assert row["escalation_score"] > 0.0
    assert row["cut_guidance"] == "micro_cut_recommended"

    # Macro-gap warning when a 16s gap splits the window
    macro_transcript = {
        "segments": [
            {"start": 0.0, "end": 10.0, "text": "First bit setup here."},
            {"start": 26.0, "end": 40.0, "text": "Completely separate second bit."},
        ]
    }
    macro_row = prefill_window(
        {"start": 0.0, "end": 40.0, "peak": 20.0, "signals": ["audio", "transcript"], "score": 4.0},
        macro_transcript,
    )
    assert macro_row["cut_guidance"] == "macro_jump_warning"

    # High-escalation Clip-4-style candidate outranks flat candidate with same base score
    flat_row = {
        "start": 100.0,
        "end": 140.0,
        "peak": 120.0,
        "signals": ["audio", "transcript"],
        "score": 4.0,
        "speech_gap_s": 2.0,
        "opening_hook": {"hook_delta": 0.0},
        "escalation_score": 0.0,
        "muted": False,
    }
    ranked = rerank_prefilled_candidates([flat_row, row])
    assert ranked[0]["peak"] == 30.0




def test_write_ass_captions_mode_aware_y_on_mixed_segments(tmp_path):
    """Captions sit at y=722 on split_stack segments and y=1280 on fullscreen_* segments."""
    ass = tmp_path / "mixed.ass"
    lines = [
        {"start": 0.2, "end": 0.7, "text": "STACK ONE", "words": [{"start": 0.2, "end": 0.7, "word": "STACK"}]},
        {"start": 1.2, "end": 1.7, "text": "FULL FACE", "words": [{"start": 1.2, "end": 1.7, "word": "FULL"}]},
        {"start": 2.2, "end": 2.7, "text": "STACK TWO", "words": [{"start": 2.2, "end": 2.7, "word": "BACK"}]},
    ]
    segment_modes = [
        {"start": 0.0, "end": 1.0, "mode": "split_stack"},
        {"start": 1.0, "end": 2.0, "mode": "fullscreen_face"},
        {"start": 2.0, "end": 3.0, "mode": "split_stack"},
    ]
    write_ass_captions(ass, lines, layout="gameplay_stack", segment_modes=segment_modes)
    body = ass.read_text(encoding="utf-8")
    text_lines = [ln for ln in body.splitlines() if ln.startswith("Dialogue: 1,")]
    assert any("STACK" in ln and ",722)" in ln for ln in text_lines)
    assert any("FULL" in ln and ",1280)" in ln for ln in text_lines)
    assert any("BACK" in ln and ",722)" in ln for ln in text_lines)
