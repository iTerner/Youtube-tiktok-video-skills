from tools.judge import (
    detect_interruptions,
    prefill_window,
    score_opening_hook,
    suggest_segments,
)


def test_score_opening_hook_boosts_strong_and_penalizes_weak():
    strong_transcript = {
        "segments": [
            {"start": 10.0, "end": 12.5, "text": "Wait, why did it just scam me for 100 dollars?"}
        ]
    }
    weak_transcript = {
        "segments": [
            {"start": 10.0, "end": 12.5, "text": "Um okay so welcome back to the stream"}
        ]
    }
    strong = score_opening_hook(strong_transcript, 10.0, 50.0)
    weak = score_opening_hook(weak_transcript, 10.0, 50.0)
    assert strong["hook_delta"] > 0
    assert "hook_first_boost" in strong["hook_flags"]
    assert weak["hook_delta"] < 0
    assert "weak_opening_penalty" in weak["hook_flags"]


def test_detect_interruptions_catches_xqc_tts_donation_and_suggests_segments():
    # Mirrors the real xQc clip_01 transcript (15:38.5 - 16:26.0) with TTS troll at 15:58 - 16:08
    transcript = {
        "segments": [
            {
                "start": 940.0,
                "end": 949.0,
                "text": "Okay zoom out again on the right of the blue model I want you to make a doughnut",
            },
            {
                "start": 949.0,
                "end": 956.0,
                "text": "I want you to use a cheese wheel. No, no, what are you doing? No, no, no, no, no",
            },
            {
                "start": 958.0,
                "end": 963.0,
                "text": "hey sky restart PC now make a new one on the right",
            },
            {
                "start": 963.0,
                "end": 968.2,
                "text": "PC now hey sky restart PC now hey sky restart",
            },
            {
                "start": 968.2,
                "end": 978.0,
                "text": "Okay now I want you to scale it so the models are like real life",
            },
            {
                "start": 978.0,
                "end": 986.0,
                "text": "Yes guy. Yes. From small to big.",
            },
        ]
    }
    interruptions = detect_interruptions(transcript, 938.5, 986.0)
    tts_hits = [item for item in interruptions if item["kind"] == "tts_donation_spam"]
    assert tts_hits
    assert tts_hits[0]["start"] >= 957.0
    assert tts_hits[0]["end"] <= 969.0

    suggested = suggest_segments(938.5, 986.0, interruptions)
    assert len(suggested) == 2
    assert suggested[0][0] == 938.5
    assert suggested[0][1] <= 960.0
    assert suggested[1][0] >= 967.0
    assert suggested[1][1] == 986.0

    # Verify prefill_window exposes the new fields
    prefill = prefill_window({"start": 938.5, "end": 986.0, "signals": ["audio"]}, transcript)
    assert "opening_hook" in prefill
    assert prefill["interruptions"] == interruptions
    assert prefill["suggested_segments"] == suggested


def test_detect_interruptions_does_not_flag_normal_streamer_repetitions():
    transcript = {
        "segments": [
            {
                "start": 938.7,
                "end": 943.9,
                "text": "Okay, now zoom out again zoom out again. I did zoom out again on the right of the blue model",
            },
            {
                "start": 944.0,
                "end": 950.0,
                "text": "Let it cook bro, just let it cook for a second, put a bottle cap next to a bottle cap",
            },
            {
                "start": 950.5,
                "end": 957.0,
                "text": "Hold on hold on, this has real life physics, like actual real life physics right here",
            },
        ]
    }
    interruptions = detect_interruptions(transcript, 938.5, 958.0)
    tts_hits = [item for item in interruptions if item["kind"] == "tts_donation_spam"]
    assert tts_hits == []
    assert suggest_segments(938.5, 958.0, interruptions) == [[938.5, 958.0]]


def test_detect_interruptions_catches_generic_tts_spam_without_hardcoding():
    transcript = {
        "segments": [
            {"start": 10.0, "end": 18.0, "text": "watch me clear this boss on the first try"},
            {
                "start": 18.5,
                "end": 26.5,
                "text": "seven seven seven check my mixtape link check my mixtape link check my mixtape link",
            },
            {"start": 27.0, "end": 35.0, "text": "oh my god we actually beat it"},
        ]
    }
    interruptions = detect_interruptions(transcript, 10.0, 35.0)
    tts_hits = [item for item in interruptions if item["kind"] == "tts_donation_spam"]
    assert len(tts_hits) == 1
    assert 18.0 <= tts_hits[0]["start"] <= 22.0
    assert 24.0 <= tts_hits[0]["end"] <= 27.0


def test_detect_interruptions_advisory_dead_gap_not_auto_cut():
    transcript = {
        "segments": [
            {"start": 10.0, "end": 15.0, "text": "watch this jump"},
            {"start": 23.0, "end": 28.0, "text": "oh I landed it"},
        ]
    }
    interruptions = detect_interruptions(transcript, 10.0, 30.0)
    gaps = [item for item in interruptions if item["kind"] == "dead_gap"]
    assert len(gaps) == 1
    assert gaps[0]["advisory"] is True
    # Advisory gaps must not be blindly excised without visual verification
    assert suggest_segments(10.0, 30.0, interruptions) == [[10.0, 30.0]]
