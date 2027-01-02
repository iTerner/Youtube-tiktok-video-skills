import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from tools.paths import ROOT
from tools.validate import ClipStop

def _find_deno() -> str | None:
    on_path = shutil.which("deno")
    if on_path:
        return "deno"
    local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
    if local_app_data:
        winget_deno = (
            Path(local_app_data)
            / "Microsoft"
            / "WinGet"
            / "Packages"
            / "DenoLand.Deno_Microsoft.Winget.Source_8wekyb3d8bbwe"
            / "deno.exe"
        )
        if winget_deno.is_file():
            return f"deno:{winget_deno}"
    return None


ATTEMPTS = 4
RETRY_WAIT_S = 2
_TEMPORARY = re.compile(r"HTTP Error (?:403|429|5\d\d)|timed? ?out|connection|IncompleteRead|ffmpeg exited", re.I)
_AUTH_MARKERS = ("sign in to confirm you", "not a bot", "use --cookies")


def default_cookies_path() -> Path:
    return ROOT / "cookies.txt"


def resolve_cookies_path(explicit: str | Path | None = None) -> Path | None:
    if explicit is not None and str(explicit).strip():
        path = Path(explicit)
        if not path.is_file():
            raise ClipStop(f"Cookies file not found: {path}")
        return path
    env_value = os.environ.get("YTDLP_COOKIES", "").strip()
    if env_value:
        path = Path(env_value)
        if not path.is_file():
            raise ClipStop(f"YTDLP_COOKIES file not found: {path}")
        return path
    default_path = default_cookies_path()
    if default_path.is_file() and default_path.stat().st_size > 0:
        return default_path
    return None


def build_ytdlp_cmd(*parts, cookies: str | Path | None = None) -> list[str]:
    cmd = ["yt-dlp"]
    deno_runtime = _find_deno()
    if deno_runtime:
        cmd.extend(["--js-runtimes", deno_runtime])
    cookies_path = resolve_cookies_path(cookies)
    if cookies_path is not None:
        cmd.extend(["--cookies", str(cookies_path)])
    cmd.extend(parts)
    return cmd


def _cookie_arg_used(args: list[str]) -> str | None:
    for idx, token in enumerate(args):
        if token == "--cookies" and idx + 1 < len(args):
            return str(args[idx + 1])
    return None


def run_ytdlp(args: list[str], dest=None):
    """Run yt-dlp. YouTube refuses a correct request now and then (HTTP 403), so try again."""
    for attempt in range(1, ATTEMPTS + 1):
        # Without a fixed encoding, Windows decodes with its own code page and stops at foreign titles.
        completed = subprocess.run(
            args, capture_output=True, encoding="utf-8", errors="replace", env={**os.environ, "PYTHONUTF8": "1"}
        )
        if completed.returncode == 0:
            return completed.stdout if dest is None else dest
        output = f"{completed.stderr or ''}\n{completed.stdout or ''}"
        _stop_on_sign_in(args, output.lower())
        if attempt == ATTEMPTS or not _TEMPORARY.search(output):
            break
        time.sleep(RETRY_WAIT_S * attempt)
    reason = next((line for line in reversed(output.splitlines()) if "ERROR" in line), output.strip()[-300:])
    print(f"yt-dlp failed: {reason}", file=sys.stderr)
    raise subprocess.CalledProcessError(
        completed.returncode, args, output=completed.stdout, stderr=completed.stderr
    )


def _stop_on_sign_in(args: list[str], output: str) -> None:
    if not any(marker in output for marker in _AUTH_MARKERS):
        return
    if cookies := _cookie_arg_used(args):
        raise ClipStop(
            f"YouTube rejected the cookies at {cookies} (expired or rotated). "
            "Re-export fresh YouTube cookies to that file and retry."
        )
    raise ClipStop(
        f"YouTube requires sign-in cookies for this video. Save exported YouTube cookies to "
        f"{default_cookies_path()} (or pass --cookies / set YTDLP_COOKIES) and retry."
    )
