import json
import shutil
from pathlib import Path

from tools.validate import ClipStop, classify_url, reject_metadata
from tools.ytdlp import build_ytdlp_cmd, run_ytdlp

MIN_FREE_BYTES = 3 * 1024 * 1024 * 1024
_UNIX_EPOCH_MIN = 1_000_000_000


def _default_runner(args, dest=None):
    return run_ytdlp(args, dest=dest)


def _ytdlp(*parts):
    return build_ytdlp_cmd(*parts)


def _ensure_disk(path: Path) -> None:
    usage = shutil.disk_usage(path if path.exists() else path.parent)
    if usage.free < MIN_FREE_BYTES:
        raise ClipStop("Not enough free disk space for the audio and 480p proxy.")


def resolve_download(dest: Path) -> Path:
    dest = Path(dest)
    if dest.exists():
        return dest
    matches = sorted(dest.parent.glob(dest.name + "*")) + sorted(dest.parent.glob(dest.stem + ".*"))
    for match in matches:
        if match.is_file():
            return match
    raise FileNotFoundError(dest)


def _normalize(actual: Path, dest: Path) -> Path:
    actual = Path(actual)
    dest = Path(dest)
    if actual.resolve() != dest.resolve():
        dest.write_bytes(actual.read_bytes())
    return dest


def fetch_metadata(url: str, runner=None) -> dict:
    classify_url(url)
    runner = runner or _default_runner
    raw = runner(_ytdlp("-J", "--skip-download", url))
    meta = json.loads(raw) if isinstance(raw, str) else raw
    reject_metadata(meta)
    return meta


def download_audio(url: str, dest: Path, runner=None) -> Path:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    _ensure_disk(dest.parent)
    runner = runner or _default_runner
    runner(_ytdlp("-f", "bestaudio", "-o", str(dest), url), dest=dest)
    actual = resolve_download(dest)
    return _normalize(actual, dest)


def download_proxy(url: str, dest: Path, runner=None) -> Path:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    _ensure_disk(dest.parent)
    runner = runner or _default_runner
    runner(
        _ytdlp(
            # H.264: one picture per second takes 50 times less time than from AV1.
            "-S",
            "res:480,vcodec:h264,proto",
            "-f",
            "bv*+ba[ext=m4a]/bv*+ba/b",
            "-o",
            str(dest),
            url,
        ),
        dest=dest,
    )
    actual = resolve_download(dest)
    return _normalize(actual, dest)


def _loads_json(raw):
    if isinstance(raw, (dict, list)):
        return raw
    if isinstance(raw, Path):
        if not raw.exists() or not raw.is_file():
            return None
        raw = raw.read_text(encoding="utf-8")
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        rows = []
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                return None
        return rows or None


def _chat_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        if "simpleText" in value:
            return str(value.get("simpleText") or "")
        runs = value.get("runs")
        if isinstance(runs, list):
            return "".join(str(part.get("text") or "") for part in runs if isinstance(part, dict))
        if "text" in value:
            return _chat_text(value.get("text"))
        if "message" in value:
            return _chat_text(value.get("message"))
    if isinstance(value, list):
        return "".join(_chat_text(part) for part in value)
    return str(value)


def _event_time(item: dict):
    offset = item.get("videoOffsetTimeMsec")
    if offset is not None:
        try:
            return float(offset) / 1000.0
        except (TypeError, ValueError):
            pass
    for key in ("start_time", "t", "time"):
        if item.get(key) is not None:
            try:
                return float(item[key])
            except (TypeError, ValueError):
                continue
    if item.get("timestamp") is not None:
        try:
            value = float(item["timestamp"])
        except (TypeError, ValueError):
            return None
        if value < _UNIX_EPOCH_MIN:
            return value
    return None


def _event_from_mapping(item: dict) -> dict | None:
    renderer = None
    for key in (
        "liveChatTextMessageRenderer",
        "liveChatPaidMessageRenderer",
        "liveChatMembershipItemRenderer",
    ):
        if isinstance(item.get(key), dict):
            renderer = item[key]
            break
    source = renderer or item
    t = _event_time(source)
    if t is None:
        t = _event_time(item)
    user = (
        source.get("user")
        or source.get("author")
        or source.get("author_id")
        or _chat_text(source.get("authorName"))
        or ""
    )
    text = (
        source.get("text")
        or source.get("message")
        or source.get("content")
        or ""
    )
    text = _chat_text(text)
    if t is None and not text and not user:
        return None
    event = {"user": str(user), "text": str(text)}
    if t is not None:
        event["t"] = float(t)
    return event


def _walk_chat(node, events: list) -> None:
    if isinstance(node, list):
        for item in node:
            _walk_chat(item, events)
        return
    if not isinstance(node, dict):
        return
    if any(key in node for key in ("t", "timestamp", "text", "message", "user", "author")):
        event = _event_from_mapping(node)
        if event is not None:
            events.append(event)
            return
    for key in (
        "comments",
        "chat",
        "events",
        "replayChatItemAction",
        "actions",
        "addChatItemAction",
        "item",
        "liveChatTextMessageRenderer",
    ):
        if key in node:
            child = node[key]
            if key == "replayChatItemAction" and isinstance(child, dict):
                offset = child.get("videoOffsetTimeMsec")
                before = len(events)
                _walk_chat(child.get("actions") or child, events)
                if offset is not None:
                    try:
                        seconds = float(offset) / 1000.0
                    except (TypeError, ValueError):
                        seconds = None
                    if seconds is not None:
                        for event in events[before:]:
                            if not event.get("t"):
                                event["t"] = seconds
                continue
            _walk_chat(child, events)


def _parse_chat_events(raw) -> list[dict]:
    payload = _loads_json(raw)
    if payload is None:
        return []
    events: list[dict] = []
    _walk_chat(payload, events)
    kept = []
    for event in events:
        if event.get("t") is None:
            continue
        event["t"] = float(event["t"])
        kept.append(event)
    return kept


def _chat_sources(raw, dest_dir: Path) -> list:
    sources = [raw]
    for path in sorted(dest_dir.glob("chat*")):
        if path.is_file() and path.name != "chat.json":
            sources.append(path)
    return sources


def _fetch_chat(url: str, dest_dir: Path, runner) -> Path | None:
    attempts = [
        _ytdlp(
            "--skip-download",
            "--write-subs",
            "--sub-langs",
            "live_chat",
            "-o",
            str(dest_dir / "chat"),
            url,
        ),
        _ytdlp(
            "--skip-download",
            "--write-comments",
            "--write-info-json",
            "-o",
            str(dest_dir / "chat"),
            url,
        ),
    ]
    dest = dest_dir / "chat.json"
    saw_success = False
    for args in attempts:
        try:
            raw = runner(args)
        except Exception:
            continue
        saw_success = True
        events = []
        for source in _chat_sources(raw, dest_dir):
            events.extend(_parse_chat_events(source))
        if events:
            dest.write_text(json.dumps(events), encoding="utf-8")
            return dest
    if saw_success:
        dest.write_text("[]", encoding="utf-8")
        return dest
    return None


def _write_runner_json(raw, dest: Path):
    payload = _loads_json(raw)
    if payload is None and isinstance(raw, Path) and raw.exists():
        payload = _loads_json(raw.read_text(encoding="utf-8"))
    if payload is None:
        if dest.exists():
            return dest
        return None
    dest.write_text(json.dumps(payload), encoding="utf-8")
    return dest


def fetch_optional_signals(url: str, dest_dir: Path, runner=None) -> dict:
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    runner = runner or _default_runner
    result = {"chat": None, "viewer_clips": None, "most_replayed": None}

    result["chat"] = _fetch_chat(url, dest_dir, runner)

    clips_dest = dest_dir / "clips.json"
    try:
        raw = runner(_ytdlp("--flat-playlist", "-J", url))
        payload = _loads_json(raw)
        entries = []
        if isinstance(payload, list):
            entries = [item for item in payload if isinstance(item, dict)]
        elif isinstance(payload, dict):
            raw_entries = payload.get("entries") or payload.get("clips") or []
            if isinstance(raw_entries, list):
                entries = [item for item in raw_entries if isinstance(item, dict)]
        clips_dest.write_text(json.dumps(entries), encoding="utf-8")
        result["viewer_clips"] = clips_dest
    except Exception:
        result["viewer_clips"] = None

    replay_dest = dest_dir / "replay.json"
    meta_path = dest_dir / "meta.json"
    meta = _loads_json(meta_path) if meta_path.is_file() else None
    heatmap = meta.get("heatmap") if isinstance(meta, dict) else None
    if heatmap:
        replay_dest.write_text(json.dumps({"heatmap": heatmap}), encoding="utf-8")
        result["most_replayed"] = replay_dest
    else:
        try:
            raw = runner(_ytdlp("-J", "--skip-download", url))
            meta = _loads_json(raw)
            heatmap = meta.get("heatmap") if isinstance(meta, dict) else None
            if heatmap:
                replay_dest.write_text(json.dumps({"heatmap": heatmap}), encoding="utf-8")
                result["most_replayed"] = replay_dest
        except Exception:
            result["most_replayed"] = None

    return result
