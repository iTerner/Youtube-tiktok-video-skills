import numpy as np
import pytest

from chess_videos.v2.pipeline import tts
from chess_videos.v2.pipeline.script_schema import BeatSpec, PostMetadata, ScriptDoc
from chess_videos.v2.pipeline.tts import (
    attach_source_punctuation,
    build_spoken_segments,
    normalize_chess_pronunciation,
)


def _sample_script() -> ScriptDoc:
    return ScriptDoc(
        trap_id="demo",
        hook="Always open with e4? Play d4 this time.",
        beats=[
            BeatSpec(say="They answer d5.", moves=["d4", "d5"]),
            BeatSpec(say="Queen to f7, and it's mate.", moves=["Qf7#"], hover_mate=True),
        ],
        caveat="If they play c6, just develop normally.",
        cta="Follow for a new trap every day.",
        post=PostMetadata(
            tiktok_title="Beat Your Friends With This Trap",
            tiktok_description="Try d4 next game. Save it! #chess #chesstips #chesstraps",
            youtube_title="Always Open With e4? Try This d4 Trap Instead #shorts",
            youtube_description="Quick chess trap.\n#chess #shorts #chesstraps",
            hashtags=["#chess", "#chesstips", "#chesstraps"],
        ),
    )


def test_build_spoken_segments_preserves_order_and_hover_pause():
    segs = build_spoken_segments(_sample_script())
    ids = [s["id"] for s in segs]
    assert ids == ["hook", "beat_0", "beat_1", "caveat", "cta"]
    assert segs[0]["pause_after_s"] == 0.12
    assert segs[1]["pause_after_s"] == 0.15
    assert segs[2]["hover_mate"] is True
    assert segs[2]["pause_after_s"] == 1.90
    assert segs[3]["pause_after_s"] == 0.16
    assert segs[4]["pause_after_s"] == 0.35


def test_normalize_chess_pronunciation_keeps_squares_clean():
    out = normalize_chess_pronunciation("Push e4, then Nf3 and Qxf7#.")
    assert "e4" in out
    assert "#" not in out


def test_normalize_chess_pronunciation_cleans_colons_and_dashes():
    out = normalize_chess_pronunciation("Watch this: knight takes e5+; if they take — boom -- mate#!")
    assert ":" not in out
    assert ";" not in out
    assert "—" not in out
    assert "--" not in out
    assert "+" not in out
    assert "#" not in out
    assert ",," not in out
    assert "  " not in out
    assert out == "Watch this, knight takes e5, if they take, boom, mate!"


def test_synthesize_narration_does_not_chop_internal_pauses_and_fades_edges(tmp_path, monkeypatch):
    def fail_if_called(*args, **kwargs):
        raise AssertionError("tighten_internal_pauses must not be called during synthesize_narration")

    async def fake_edge(text, out_mp3, voice, rate):
        out_mp3.write_bytes(b"FAKE_MP3" * 300)
        return [
            {"w": "knight", "s": 0.0, "e": 0.25},
            {"w": "f3", "s": 0.80, "e": 1.0},
        ]

    monkeypatch.setattr(tts, "tighten_internal_pauses", fail_if_called)
    monkeypatch.setattr(tts, "_edge_synth_segment", fake_edge)
    monkeypatch.setattr(tts, "_mp3_to_48k_mono", lambda mp3, wav: np.ones(48000, dtype=np.float32) * 0.2)
    monkeypatch.setattr(tts.time, "sleep", lambda _: None)

    res = tts.synthesize_narration(_sample_script(), tmp_path)
    assert res["engine"] == "edge_tts"

    # Verify _trim_silence applies a 20 ms linear fade-in and fade-out
    raw = np.ones(tts.SAMPLE_RATE, dtype=np.float32) * 0.5
    trimmed, _ = tts._trim_silence(raw)
    assert trimmed[0] == pytest.approx(0.0, abs=1e-6)
    assert trimmed[-1] == pytest.approx(0.0, abs=1e-6)
    assert trimmed[len(trimmed) // 2] == pytest.approx(0.5, abs=1e-6)


def test_edge_tts_retries_transient_failure_and_keeps_single_voice(tmp_path, monkeypatch):
    calls = {"n": 0}

    async def fake_edge(text, out_mp3, voice, rate):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("transient 503")
        out_mp3.write_bytes(b"FAKE_MP3" * 300)
        return [{"w": "hello", "s": 0.0, "e": 0.4}]

    monkeypatch.setattr(tts, "_edge_synth_segment", fake_edge)
    monkeypatch.setattr(tts, "_mp3_to_48k_mono", lambda mp3, wav: np.ones(24000, dtype=np.float32) * 0.1)
    monkeypatch.setattr(tts.time, "sleep", lambda _: None)

    res = tts.synthesize_narration(_sample_script(), tmp_path)
    assert res["engine"] == "edge_tts"
    assert calls["n"] >= 5  # retried transient failure without falling back to Kokoro


def test_forbids_mid_video_kokoro_fallback(tmp_path, monkeypatch):
    calls = {"n": 0}

    async def fake_edge(text, out_mp3, voice, rate):
        calls["n"] += 1
        if calls["n"] == 1:
            out_mp3.write_bytes(b"FAKE_MP3" * 300)
            return [{"w": "ok", "s": 0.0, "e": 0.3}]
        raise RuntimeError("persistent failure on beat_0")

    monkeypatch.setattr(tts, "_edge_synth_segment", fake_edge)
    monkeypatch.setattr(tts, "_mp3_to_48k_mono", lambda mp3, wav: np.ones(24000, dtype=np.float32) * 0.1)
    monkeypatch.setattr(tts.time, "sleep", lambda _: None)

    with pytest.raises(RuntimeError, match="single-voice"):
        tts.synthesize_narration(_sample_script(), tmp_path, max_retries=2)


def test_tighten_internal_pauses_compresses_long_gap():
    sr = tts.SAMPLE_RATE
    # 1.6 s audio with speech tones around [0.0, 0.30] and [1.10, 1.45] and silence in between (0.80 s gap)
    audio = np.zeros(int(1.6 * sr), dtype=np.float32)
    t1 = np.linspace(0, 0.30, int(0.30 * sr), endpoint=False)
    audio[: len(t1)] = (0.3 * np.sin(2 * np.pi * 220 * t1)).astype(np.float32)
    t2 = np.linspace(0, 0.35, int(0.35 * sr), endpoint=False)
    s2 = int(1.10 * sr)
    audio[s2 : s2 + len(t2)] = (0.3 * np.sin(2 * np.pi * 330 * t2)).astype(np.float32)

    words = [
        {"w": "knight", "s": 0.0, "e": 0.30},
        {"w": "f3", "s": 1.10, "e": 1.45},
    ]

    out_audio, out_words = tts.tighten_internal_pauses(
        audio, words, sr=sr, max_pause_s=0.28, target_pause_s=0.14
    )

    # Gap of 0.80 s should be compressed to ~0.14 s (0.66 s removed)
    assert len(out_audio) < len(audio)
    removed_s = (len(audio) - len(out_audio)) / sr
    assert abs(removed_s - 0.66) < 0.02

    new_gap = out_words[1]["s"] - out_words[0]["e"]
    assert abs(new_gap - 0.14) < 0.02
    assert out_words[0]["s"] == 0.0
    assert out_words[0]["e"] == 0.30
    assert abs(out_words[1]["e"] - (1.45 - removed_s)) < 0.02
    assert out_audio.dtype == np.float32


def test_attach_source_punctuation_preserves_question_and_period():
    words = [
        {"w": "Can", "s": 0.0, "e": 0.15},
        {"w": "you", "s": 0.16, "e": 0.30},
        {"w": "see", "s": 0.31, "e": 0.48},
        {"w": "it", "s": 0.49, "e": 0.62},
        {"w": "Queen", "s": 0.85, "e": 1.05},
        {"w": "to", "s": 1.06, "e": 1.15},
        {"w": "f7", "s": 1.16, "e": 1.40},
        {"w": "and", "s": 1.45, "e": 1.55},
        {"w": "checkmate", "s": 1.56, "e": 1.95},
    ]
    source = "Can you see it? Queen to f7, and checkmate."
    aligned = attach_source_punctuation(words, source)
    assert [w["w"] for w in aligned] == [
        "Can",
        "you",
        "see",
        "it?",
        "Queen",
        "to",
        "f7,",
        "and",
        "checkmate.",
    ]
    # Also restores source casing when Whisper emits wrong case (e.g. "can", "F7")
    whisper_like = [
        {"w": "can", "s": 0.0, "e": 0.15},
        {"w": "you", "s": 0.16, "e": 0.30},
        {"w": "see", "s": 0.31, "e": 0.48},
        {"w": "it", "s": 0.49, "e": 0.62},
        {"w": "Queen", "s": 0.85, "e": 1.05},
        {"w": "to", "s": 1.06, "e": 1.15},
        {"w": "F7", "s": 1.16, "e": 1.40},
    ]
    aligned_case = attach_source_punctuation(whisper_like, "Can you see it? Queen to f7,")
    assert [w["w"] for w in aligned_case] == ["Can", "you", "see", "it?", "Queen", "to", "f7,"]
    # Timestamps are preserved unchanged
    assert aligned[3]["s"] == 0.49
    assert aligned[3]["e"] == 0.62


def test_hover_mate_beat_holds_nearly_two_seconds_before_cta():
    segs = build_spoken_segments(_sample_script())
    mate_segs = [s for s in segs if s["hover_mate"]]
    assert len(mate_segs) == 1
    assert mate_segs[0]["pause_after_s"] == pytest.approx(1.90)


def test_split_clauses_for_question_pauses_and_end_of_beat_question():
    clauses = tts.split_clauses_for_question_pauses(
        "Mate in one. Can you see it? Queen to f7, and it is checkmate.",
        question_pause_s=1.5,
    )
    assert clauses == [
        ("Mate in one. Can you see it?", 1.5),
        ("Queen to f7, and it is checkmate.", 0.0),
    ]

    # Single trailing question does not split internally (handled by segment pause_after_s)
    single = tts.split_clauses_for_question_pauses("Can you see it?", question_pause_s=1.5)
    assert single == [("Can you see it?", 0.0)]

    # Quoted mid-beat question splits cleanly after closing quote
    quoted = tts.split_clauses_for_question_pauses(
        'He asked, "Can you see the mate?" White plays Queen to f7.',
        question_pause_s=1.5,
    )
    assert quoted == [
        ('He asked, "Can you see the mate?"', 1.5),
        ("White plays Queen to f7.", 0.0),
    ]

    script = ScriptDoc(
        trap_id="q_pause_demo",
        hook="Always open with e4?",
        beats=[
            BeatSpec(say="Can you see the mate in one?", moves=["e4"], question_pause_s=1.6),
            BeatSpec(say="Queen to f7, and checkmate.", moves=["e5"]),
        ],
        cta="Follow for more.",
        post=_sample_script().post,
    )
    segs = build_spoken_segments(script)
    # Hook stays snappy even when ending with '?'
    assert segs[0]["pause_after_s"] == pytest.approx(0.12)
    assert segs[0]["question_pause_s"] == pytest.approx(0.0)
    # Viewer question beat pauses 1.6 s before next beat
    assert segs[1]["pause_after_s"] == pytest.approx(1.6)


def test_synthesize_narration_inserts_silence_after_mid_beat_question(tmp_path, monkeypatch):
    script = ScriptDoc(
        trap_id="mid_q_demo",
        hook="Watch this trap.",
        beats=[
            BeatSpec(
                say="Mate in one. Can you see it? Queen to f7, and checkmate.",
                moves=["e4"],
                question_pause_s=1.5,
            ),
            BeatSpec(say="Game over.", moves=["e5"]),
        ],
        cta="Follow for more.",
        post=_sample_script().post,
    )

    async def fake_edge(text, out_mp3, voice, rate):
        out_mp3.write_bytes(b"FAKE_MP3" * 300)
        toks = text.split()
        out = []
        t = 0.0
        for tok in toks:
            out.append({"w": tok.strip(".,?!"), "s": round(t, 3), "e": round(t + 0.15, 3)})
            t += 0.18
        return out

    # Return 1.5s of non-silent audio per clause (>= max fake word timestamp 1.23s)
    monkeypatch.setattr(tts, "_edge_synth_segment", fake_edge)
    monkeypatch.setattr(
        tts,
        "_mp3_to_48k_mono",
        lambda mp3, wav: np.ones(int(1.5 * tts.SAMPLE_RATE), dtype=np.float32) * 0.2,
    )
    monkeypatch.setattr(tts.time, "sleep", lambda _: None)

    res = tts.synthesize_narration(script, tmp_path)
    beat0_words = [w for w in res["words"] if w["seg_id"] == "beat_0"]
    it_word = next(w for w in beat0_words if w["w"] == "it?")
    queen_word = next(w for w in beat0_words if w["w"] == "Queen")
    # Gap between "it?" and "Queen" must include the 1.5s question pause
    assert queen_word["s"] - it_word["e"] >= 1.45

    beat0_seg = next(s for s in res["segments"] if s["id"] == "beat_0")
    assert "question_pauses" in beat0_seg
    qp = beat0_seg["question_pauses"][0]
    assert qp["t_end"] - qp["t_start"] == pytest.approx(1.5, abs=0.02)


def test_two_tier_question_pause_defaults_for_engagement_vs_puzzle():
    script = ScriptDoc(
        trap_id="two_tier_q_demo",
        hook="Always open with e4?",
        beats=[
            BeatSpec(
                say="Do you know what this defense is called? Comment it below.",
                moves=[],
                hover_mate=False,
            ),
            BeatSpec(
                say="Mate in one. Can you see it? Queen to f7, and it's mate.",
                moves=["e4"],
                hover_mate=True,
            ),
        ],
        cta="Follow for more.",
        post=_sample_script().post,
    )
    segs = build_spoken_segments(script)
    # Hook question: 0.0 s extra pause
    assert segs[0]["question_pause_s"] == pytest.approx(0.0)
    # Mid-video engagement question: crisp 0.70 s default (half of 1.5 s)
    assert segs[1]["question_pause_s"] == pytest.approx(0.70)
    # Final hover_mate puzzle question: full 1.50 s thinking pause
    assert segs[2]["question_pause_s"] == pytest.approx(1.50)


def test_rewind_cue_sentence_inserts_automatic_065s_settle_pause():
    clauses = tts.split_clauses_for_pauses(
        "Rewind one move. Suppose the king walks up to e7.",
        question_pause_s=0.70,
        rewind_pause_s=0.65,
    )
    assert clauses == [
        ("Rewind one move.", 0.65),
        ("Suppose the king walks up to e7.", 0.0),
    ]

    # Non-rewind beat does not insert rewind pause
    plain = tts.split_clauses_for_pauses(
        "Rewind one move. Suppose the king walks up to e7.",
        question_pause_s=0.70,
        rewind_pause_s=0.0,
    )
    assert plain == [("Rewind one move. Suppose the king walks up to e7.", 0.0)]

    script = ScriptDoc(
        trap_id="rewind_pause_seg_demo",
        hook="Watch this trap.",
        beats=[
            BeatSpec(say="Play e4 and e5.", moves=["e4", "e5"]),
            BeatSpec(say="Rewind one move. Play d4 instead.", rewind_plies=1, moves=["d4"]),
        ],
        cta="Follow for more.",
        post=_sample_script().post,
    )
    segs = build_spoken_segments(script)
    assert segs[1]["rewind_pause_s"] == pytest.approx(0.0)
    assert segs[2]["rewind_pause_s"] == pytest.approx(0.65)

    # Lead-in question before rewind cue inserts BOTH question pause and rewind settle pause
    lead_in = tts.split_clauses_for_pauses(
        "Wait, what if he declines? Let's rewind one move. Suppose he plays Nf6.",
        question_pause_s=0.70,
        rewind_pause_s=0.65,
    )
    assert lead_in == [
        ("Wait, what if he declines?", 0.70),
        ("Let's rewind one move.", 0.65),
        ("Suppose he plays Nf6.", 0.0),
    ]
