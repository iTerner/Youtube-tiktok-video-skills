from __future__ import annotations

import argparse
import http.server
import json
import socketserver
import subprocess
import threading
from pathlib import Path
import playwright.sync_api as pw
from chess_videos.v2.pipeline.script_schema import TimelineDoc

WEB_DIR = Path(__file__).resolve().parents[1] / "web"
SHARED_NODE_MODULES = Path(__file__).resolve().parents[2] / "web" / "node_modules"


class _ReusableTCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def _start_static_server(directory: Path) -> tuple[socketserver.TCPServer, int]:
    root = str(directory.resolve())
    node_modules_root = SHARED_NODE_MODULES.resolve()

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=root, **kwargs)

        def translate_path(self, path: str) -> str:
            clean = path.split("?", 1)[0].split("#", 1)[0]
            if clean == "/node_modules" or clean.startswith("/node_modules/"):
                rel = clean[len("/node_modules"):].lstrip("/")
                parts = [p for p in rel.split("/") if p and p not in (".", "..")]
                return str(node_modules_root.joinpath(*parts))
            return super().translate_path(path)

        def log_message(self, format, *args):
            pass

    srv = _ReusableTCPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, port


def _launch_browser(p):
    for gl_args in (
        ["--use-gl=angle", "--use-angle=d3d11", "--enable-webgl"],
        ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
    ):
        try:
            browser = p.chromium.launch(headless=True, args=gl_args)
            return browser
        except Exception:
            continue
    raise RuntimeError("Could not launch Chromium with WebGL")


def render_video(
    timeline_path: Path,
    audio_path: Path,
    out_mp4: Path,
    fps: int | None = None,
    max_seconds: float | None = None,
) -> Path:
    tl_raw = json.loads(timeline_path.read_text(encoding="utf-8"))
    tl = TimelineDoc(**tl_raw)
    target_fps = fps or tl.fps
    duration = min(tl.duration, max_seconds) if max_seconds else tl.duration
    total_frames = int(round(duration * target_fps))

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    srv, port = _start_static_server(WEB_DIR)

    ffmpeg_cmd = [
        "ffmpeg", "-v", "error", "-y",
        "-f", "image2pipe", "-vcodec", "mjpeg", "-framerate", str(target_fps), "-i", "-",
        "-i", str(audio_path),
        "-c:v", "libx264", "-profile:v", "high", "-crf", "16", "-preset", "slow",
        "-pix_fmt", "yuv420p", "-r", str(target_fps),
        "-c:a", "copy", "-movflags", "+faststart",
        str(out_mp4),
    ]
    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None

    render_error: Exception | None = None
    try:
        with pw.sync_playwright() as p:
            browser = _launch_browser(p)
            try:
                page = browser.new_page(viewport={"width": 1080, "height": 1920}, device_scale_factor=1)
                page_errors: list[str] = []
                page.on("pageerror", lambda err: page_errors.append(str(err)))
                page.goto(f"http://127.0.0.1:{port}/index.html", wait_until="domcontentloaded")
                page.wait_for_function("window.CHESS_READY === true", timeout=30000)
                page.evaluate("(tl) => window.loadTimeline(tl)", tl_raw)

                for frame_idx in range(total_frames):
                    t = frame_idx / float(target_fps)
                    page.evaluate("(t) => window.renderAt(t)", t)
                    jpg = page.screenshot(type="jpeg", quality=95)
                    proc.stdin.write(jpg)

                if page_errors:
                    raise RuntimeError(f"Page errors during render: {page_errors}")
            finally:
                browser.close()
    except Exception as exc:
        render_error = exc
        raise
    finally:
        try:
            proc.stdin.close()
        except Exception:
            pass
        ret = proc.wait()
        srv.shutdown()
        srv.server_close()
        if render_error is None and ret != 0:
            raise RuntimeError(f"ffmpeg exited with code {ret}")

    return out_mp4


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeline", required=True, type=Path)
    parser.add_argument("--audio", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--fps", type=int, default=None)
    parser.add_argument("--max-seconds", type=float, default=None)
    args = parser.parse_args()
    render_video(args.timeline, args.audio, args.out, fps=args.fps, max_seconds=args.max_seconds)


if __name__ == "__main__":
    main()
