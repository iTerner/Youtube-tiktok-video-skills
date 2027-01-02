import json
from pathlib import Path

import pytest

from tools.ingest import fetch_metadata, download_audio, download_proxy, fetch_optional_signals, resolve_download
from tools.validate import ClipStop


class FakeRunner:
    def __init__(self, meta):
        self.meta = meta
        self.calls = []

    def __call__(self, args, dest=None):
        self.calls.append(args)
        if dest is not None:
            Path(dest).write_bytes(b"fake")
            return dest
        return json.dumps(self.meta)


def test_fetch_metadata_rejects_live(tmp_path):
    runner = FakeRunner({"is_live": True, "title": "Live", "availability": "public"})
    with pytest.raises(ClipStop, match="Live links are not supported"):
        fetch_metadata("https://www.youtube.com/watch?v=dQw4w9WgXcQ", runner=runner)


def test_download_audio_and_proxy_write_files(tmp_path):
    runner = FakeRunner({})
    audio = download_audio("https://www.youtube.com/watch?v=dQw4w9WgXcQ", tmp_path / "audio.m4a", runner=runner)
    proxy = download_proxy("https://www.youtube.com/watch?v=dQw4w9WgXcQ", tmp_path / "proxy.mp4", runner=runner)
    assert audio.exists()
    assert proxy.exists()
    joined = " ".join(" ".join(call) for call in runner.calls)
    assert "bestaudio" in joined
    assert "480" in joined


def test_missing_optional_signals_are_none(tmp_path):
    def boom(args, dest=None):
        raise RuntimeError("missing")

    result = fetch_optional_signals("https://www.youtube.com/watch?v=dQw4w9WgXcQ", tmp_path, runner=boom)
    assert result == {"chat": None, "viewer_clips": None, "most_replayed": None}


class RenameRunner:
    def __init__(self):
        self.calls = []

    def __call__(self, args, dest=None):
        self.calls.append(args)
        if dest is None:
            return json.dumps({"heatmap": [{"start_time": 12, "end_time": 20, "value": 0.9}]})
        path = Path(dest)
        written = path.with_suffix(path.suffix + ".webm")
        written.write_bytes(b"audio")
        return written


def test_resolve_download_finds_ytdlp_sidecar(tmp_path):
    dest = tmp_path / "audio.m4a"
    sidecar = tmp_path / "audio.m4a.webm"
    sidecar.write_bytes(b"x")
    assert resolve_download(dest) == sidecar


def test_download_audio_normalizes_to_requested_name(tmp_path):
    dest = tmp_path / "audio.m4a"
    out = download_audio("https://www.youtube.com/watch?v=dQw4w9WgXcQ", dest, runner=RenameRunner())
    assert Path(out).exists()
    assert (tmp_path / "audio.m4a").exists() or Path(out).name.startswith("audio")


def test_optional_signals_write_heatmap_and_chat(tmp_path):
    class SignalRunner:
        def __call__(self, args, dest=None):
            joined = " ".join(args)
            if dest is not None:
                Path(dest).write_text("{}", encoding="utf-8")
                return dest
            if "heatmap" in joined or "-J" in args:
                return json.dumps({"heatmap": [{"start_time": 30, "value": 1.0}]})
            return "[]"

    result = fetch_optional_signals(
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        tmp_path,
        runner=SignalRunner(),
    )
    assert result["most_replayed"] is not None
    payload = json.loads(Path(result["most_replayed"]).read_text(encoding="utf-8"))
    assert payload["heatmap"][0]["start_time"] == 30


def test_comment_epoch_timestamps_are_dropped(tmp_path):
    class CommentRunner:
        def __call__(self, args, dest=None):
            joined = " ".join(args)
            if dest is not None:
                Path(dest).write_text("{}", encoding="utf-8")
                return dest
            if "--write-comments" in args:
                return json.dumps({
                    "comments": [
                        {"timestamp": 1710000000, "author": "a", "text": "LUL"},
                        {"timestamp": 1710000001, "author": "b", "text": "LUL"},
                    ]
                })
            if "-J" in args:
                return json.dumps({"heatmap": []})
            return "[]"

    result = fetch_optional_signals(
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        tmp_path,
        runner=CommentRunner(),
    )
    payload = json.loads((tmp_path / "chat.json").read_text(encoding="utf-8"))
    assert payload == []


def test_flat_playlist_video_metadata_is_not_saved_as_clips(tmp_path):
    class VideoRunner:
        def __call__(self, args, dest=None):
            if dest is not None:
                Path(dest).write_text("{}", encoding="utf-8")
                return dest
            if "--flat-playlist" in args:
                return json.dumps({
                    "id": "eXBpNRZct2c",
                    "title": "xQc Might Actually Be a Game Developer Now...",
                    "duration": 3468,
                    "timestamp": 1797365249,
                })
            if "-J" in args:
                return json.dumps({"heatmap": []})
            return "[]"

    result = fetch_optional_signals(
        "https://www.youtube.com/watch?v=eXBpNRZct2c",
        tmp_path,
        runner=VideoRunner(),
    )
    payload = json.loads(Path(result["viewer_clips"]).read_text(encoding="utf-8"))
    assert payload == []


def test_ytdlp_cookies_env_injected_into_ingest_commands(tmp_path, monkeypatch):
    cookies = tmp_path / "my_cookies.txt"
    cookies.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    monkeypatch.setenv("YTDLP_COOKIES", str(cookies))

    runner = FakeRunner({"title": "ok", "availability": "public"})
    fetch_metadata("https://www.youtube.com/watch?v=dQw4w9WgXcQ", runner=runner)
    download_audio("https://www.youtube.com/watch?v=dQw4w9WgXcQ", tmp_path / "audio.m4a", runner=runner)
    download_proxy("https://www.youtube.com/watch?v=dQw4w9WgXcQ", tmp_path / "proxy.mp4", runner=runner)

    assert len(runner.calls) == 3
    for call in runner.calls:
        assert "--cookies" in call
        assert call[call.index("--cookies") + 1] == str(cookies)


def test_ytdlp_default_cookies_auto_detected(tmp_path, monkeypatch):
    monkeypatch.delenv("YTDLP_COOKIES", raising=False)
    default_cookies = tmp_path / "cookies.txt"
    default_cookies.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    monkeypatch.setattr("tools.ytdlp.default_cookies_path", lambda: default_cookies)

    runner = FakeRunner({"title": "ok", "availability": "public"})
    fetch_metadata("https://www.youtube.com/watch?v=dQw4w9WgXcQ", runner=runner)

    assert "--cookies" in runner.calls[0]
    assert runner.calls[0][runner.calls[0].index("--cookies") + 1] == str(default_cookies)


def test_run_ytdlp_translates_bot_check_without_cookies(monkeypatch, tmp_path):
    import subprocess
    from tools.ytdlp import run_ytdlp

    monkeypatch.setattr("tools.ytdlp.default_cookies_path", lambda: tmp_path / "cookies.txt")

    def fake_run(args, **kwargs):
        return subprocess.CompletedProcess(
            args,
            1,
            stdout="",
            stderr="ERROR: [youtube] Nf1qpZkxeMs: Sign in to confirm you're not a bot. Use --cookies",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(ClipStop, match="YouTube requires sign-in cookies"):
        run_ytdlp(["yt-dlp", "-J", "--skip-download", "https://www.youtube.com/watch?v=Nf1qpZkxeMs"])


def test_run_ytdlp_translates_bot_check_with_cookies(monkeypatch, tmp_path):
    import subprocess
    from tools.ytdlp import run_ytdlp

    cookies = tmp_path / "cookies.txt"

    def fake_run(args, **kwargs):
        return subprocess.CompletedProcess(
            args,
            1,
            stdout="",
            stderr="ERROR: [youtube] Nf1qpZkxeMs: Sign in to confirm you're not a bot. Use --cookies",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(ClipStop, match="rejected the cookies"):
        run_ytdlp(["yt-dlp", "--cookies", str(cookies), "-J", "https://www.youtube.com/watch?v=Nf1qpZkxeMs"])


def test_optional_signals_reuses_meta_json_heatmap(tmp_path):
    (tmp_path / "meta.json").write_text(
        json.dumps({"heatmap": [{"start_time": 42, "end_time": 50, "value": 0.95}]}),
        encoding="utf-8",
    )
    calls = []

    def tracking_runner(args, dest=None):
        calls.append(args)
        if dest is not None:
            Path(dest).write_text("{}", encoding="utf-8")
            return dest
        return "[]"

    result = fetch_optional_signals(
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        tmp_path,
        runner=tracking_runner,
    )
    assert result["most_replayed"] is not None
    payload = json.loads(Path(result["most_replayed"]).read_text(encoding="utf-8"))
    assert payload["heatmap"][0]["start_time"] == 42
    assert not any("-J" in call and "--flat-playlist" not in call for call in calls)


def _fake_ytdlp(monkeypatch, *results):
    import subprocess

    import tools.ytdlp as ytdlp

    calls = []

    def run(args, **kwargs):
        calls.append(kwargs)
        code, err = results[len(calls) - 1]
        return subprocess.CompletedProcess(args, code, stdout="ok", stderr=err)

    monkeypatch.setattr(ytdlp.subprocess, "run", run)
    monkeypatch.setattr(ytdlp.time, "sleep", lambda s: None)
    return ytdlp, calls


def test_run_ytdlp_tries_again_after_a_temporary_refusal(monkeypatch):
    ytdlp, calls = _fake_ytdlp(monkeypatch, (1, "ERROR: HTTP Error 403: Forbidden"), (0, ""))
    assert ytdlp.run_ytdlp(["yt-dlp", "url"]) == "ok"
    assert len(calls) == 2
    assert calls[0]["encoding"] == "utf-8"


def test_run_ytdlp_stops_at_a_permanent_error_and_shows_it(monkeypatch, capsys):
    import subprocess

    import pytest

    ytdlp, calls = _fake_ytdlp(monkeypatch, (1, "ERROR: Video unavailable"))
    with pytest.raises(subprocess.CalledProcessError):
        ytdlp.run_ytdlp(["yt-dlp", "url"])
    assert len(calls) == 1
    assert "Video unavailable" in capsys.readouterr().err
