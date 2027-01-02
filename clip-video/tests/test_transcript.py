from tools.transcript import needs_medium_retry, transcribe_audio, transcript_signals, whisper_runtime


def test_story_and_reaction_cues_nominate():
    transcript = {
        "language": "en",
        "segments": [
            {"start": 10.0, "end": 12.0, "text": "let me tell you what happened", "words": []},
            {"start": 40.0, "end": 41.0, "text": "nice weather", "words": []},
        ],
    }
    hits = transcript_signals(transcript)
    assert any(abs(h["t"] - 10.0) < 0.1 for h in hits)
    assert all(h["kind"] == "transcript" for h in hits)


def test_unreadable_shout_needs_medium():
    assert needs_medium_retry("") is True
    assert needs_medium_retry("...") is True
    assert needs_medium_retry("no way that just happened") is False


def test_whisper_runtime_uses_cpu_without_gpu(monkeypatch):
    monkeypatch.setattr("tools.transcript.cuda_available", lambda: False)
    assert whisper_runtime() == ("cpu", "int8")


def test_whisper_runtime_uses_cuda_with_gpu(monkeypatch):
    monkeypatch.setattr("tools.transcript.cuda_available", lambda: True)
    assert whisper_runtime() == ("cuda", "float16")


def test_transcribe_audio_uses_detected_runtime(tmp_path, monkeypatch):
    captured = {}

    class FakeInfo:
        language = "en"

    class FakeModel:
        def __init__(self, model_size, device, compute_type):
            captured["model_size"] = model_size
            captured["device"] = device
            captured["compute_type"] = compute_type

        def transcribe(self, path, word_timestamps=True):
            captured["path"] = path
            captured["word_timestamps"] = word_timestamps
            return [], FakeInfo()

    monkeypatch.setattr("tools.transcript.whisper_runtime", lambda: ("cuda", "float16"))
    monkeypatch.setattr("faster_whisper.WhisperModel", FakeModel)
    audio = tmp_path / "audio.wav"
    audio.write_bytes(b"wav")
    result = transcribe_audio(audio, model_size="small")
    assert captured["device"] == "cuda"
    assert captured["compute_type"] == "float16"
    assert captured["model_size"] == "small"
    assert result["language"] == "en"


def test_transcribe_audio_falls_back_to_cpu_if_cuda_fails(tmp_path, monkeypatch):
    captured = []

    class FakeInfo:
        language = "en"

    class FakeModel:
        def __init__(self, model_size, device, compute_type):
            captured.append((device, compute_type))
            if device == "cuda":
                raise RuntimeError("CUDA failed")

        def transcribe(self, path, word_timestamps=True):
            return [], FakeInfo()

    monkeypatch.setattr("tools.transcript.whisper_runtime", lambda: ("cuda", "float16"))
    monkeypatch.setattr("faster_whisper.WhisperModel", FakeModel)
    audio = tmp_path / "audio.wav"
    audio.write_bytes(b"wav")
    transcribe_audio(audio)
    assert captured == [("cuda", "float16"), ("cpu", "int8")]


def test_transcript_signals_catches_reaction_cues():
    transcript = {
        "segments": [
            {"start": 10.0, "end": 12.0, "text": "are you kidding me right now"},
            {"start": 30.0, "end": 32.0, "text": "what are you doing"},
            {"start": 50.0, "end": 52.0, "text": "moving the file now"},
        ]
    }
    hits = transcript_signals(transcript)
    assert [h["t"] for h in hits] == [10.0, 30.0]


def test_build_initial_prompt_and_normalize_transcript_slips():
    from tools.transcript import (
        build_initial_prompt,
        normalize_transcript,
        normalize_transcript_text,
    )

    prompt = build_initial_prompt({
        "channel": "xQc",
        "title": "xQc is making his own Battle Royale with AI",
    })
    assert "xQc" in prompt
    assert "Battle Royale" in prompt
    assert "low-key though" in prompt
    assert "Claude Code" in prompt

    assert normalize_transcript_text("chat low keto I like the looting") == "chat low-key though I like the looting"
    assert normalize_transcript_text("low key crazy") == "low-key crazy"
    assert normalize_transcript_text("install cloud code on my AI PC") == "install Claude Code on my AI PC"
    # Outside AI context, don't aggressively rewrite unrelated phrases
    assert normalize_transcript_text("the rain cloud code red", context="") == "the rain cloud code red"

    norm = normalize_transcript(
        {
            "language": "en",
            "segments": [{
                "start": 0.0,
                "end": 2.0,
                "text": "chat low keto install cloud code on AI PC",
                "words": [
                    {"start": 0.0, "end": 0.2, "word": "chat"},
                    {"start": 0.2, "end": 0.4, "word": "low"},
                    {"start": 0.4, "end": 0.7, "word": "keto"},
                    {"start": 0.7, "end": 1.0, "word": "install"},
                    {"start": 1.0, "end": 1.3, "word": "cloud"},
                    {"start": 1.3, "end": 1.6, "word": "code"},
                ],
            }],
        },
        context="xQc AI coding",
    )
    seg = norm["segments"][0]
    assert "low-key though" in seg["text"]
    assert "Claude Code" in seg["text"]
    assert [w["word"] for w in seg["words"]] == ["chat", "low-key", "though", "install", "Claude", "Code"]

    # Cross-segment AI context with empty external context must keep seg text and words in sync
    cross = normalize_transcript(
        {
            "language": "en",
            "segments": [
                {
                    "start": 0.0,
                    "end": 1.0,
                    "text": "building a battle royale with AI",
                    "words": [{"start": 0.0, "end": 0.5, "word": "building"}, {"start": 0.5, "end": 1.0, "word": "AI"}],
                },
                {
                    "start": 1.0,
                    "end": 2.0,
                    "text": "using cloud code low-keto",
                    "words": [
                        {"start": 1.0, "end": 1.2, "word": "using"},
                        {"start": 1.2, "end": 1.5, "word": "cloud"},
                        {"start": 1.5, "end": 1.8, "word": "code"},
                    ],
                },
            ],
        },
        context="",
    )
    assert cross["segments"][1]["text"] == "using Claude Code low-key though"
    assert [w["word"] for w in cross["segments"][1]["words"]] == ["using", "Claude", "Code"]


def test_fill_gaps_adds_only_speech_that_the_first_pass_missed():
    from tools.transcript import fill_gaps

    def segment(*words):
        packed = [{"start": a, "end": b, "word": w} for a, b, w in words]
        return {"start": packed[0]["start"], "end": packed[-1]["end"], "text": "", "words": packed}

    first = {"language": "en", "segments": [segment((0.2, 0.5, "good"), (0.5, 0.9, "job")), segment((6.0, 6.4, "HR"))]}
    second = {
        "language": "en",
        "segments": [segment((0.2, 0.6, "god"), (3.0, 3.4, "are"), (3.4, 3.8, "you")), segment((8.0, 8.3, "ow"))],
    }
    words = [w["word"] for s in fill_gaps(first, second)["segments"] for w in s["words"]]
    assert words == ["good", "job", "are", "you", "HR", "ow"]


def test_sentences_without_their_own_time_are_invented():
    from types import SimpleNamespace as Segment

    from tools.transcript import _is_invented

    def segment(*spans, **scores):
        return Segment(words=[Segment(start=a, end=b, word="w") for a, b in spans], **scores)

    assert not _is_invented(segment((0, 0.2), (0.2, 0.4), (0.4, 0.42), (0.5, 0.9)))
    assert _is_invented(segment((4.3, 4.3), (4.3, 4.3), (4.3, 4.3), (4.3, 4.8)))
    assert _is_invented(segment((0, 0.2), no_speech_prob=0.9, avg_logprob=-0.8))
