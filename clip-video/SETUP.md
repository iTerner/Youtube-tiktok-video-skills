# Setup Guide (`clip-video`)

This skill folder is self-contained and portable. Run all commands from inside `clip-video/`.

## 1. System Prerequisites

Install the following CLI tools and ensure they are on `PATH`:

- **Python** 3.10–3.12
- **ffmpeg** and **ffprobe** (with `libx264` and `libass` / `subtitles` filter support)
- **deno** (JavaScript runtime used by `yt-dlp` for YouTube extraction; auto-detected on `PATH` or via standard Windows WinGet install location)
- **yt-dlp** (also installed via `requirements.txt`)

### Windows (PowerShell)
```powershell
winget install Gyan.FFmpeg
winget install DenoLand.Deno
# Open a new terminal after this, so that Windows finds both programs.
```

### macOS
```bash
brew install ffmpeg-full deno   # plain ffmpeg has no libass and no drawtext
export PATH="$(brew --prefix ffmpeg-full)/bin:$PATH"
```

### Linux (Debian/Ubuntu)
```bash
sudo apt update
sudo apt install -y ffmpeg
curl -fsSL https://deno.land/install.sh | sh
```

## 2. Python Environment

From inside `clip-video/`:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

On macOS/Linux, activate with `source .venv/bin/activate`.

### Graphics chip (optional)

The skill uses an NVIDIA (CUDA) graphics chip when it finds one. Without it, speech recognition runs on the processor with the same models and the same quality, only slower.

## 3. Bundled Face-Detection Model

The YuNet ONNX model (`models/face_detection_yunet_2023mar.onnx`) is bundled inside this folder and loaded relative to the skill root-no extra download is needed.

## 4. Fonts

`tools/fonts.py` finds the installed fonts:

| Text | Windows | macOS |
| --- | --- | --- |
| Captions, cover words, top title, hook emphasis | Impact | Impact |
| Hook card | Segoe UI Black | Arial Black |
| Emoji | Segoe UI Emoji | Apple Color Emoji |

On Linux, install Impact (`ttf-mscorefonts-installer`) and `fonts-noto-color-emoji`.

## 5. YouTube Cookies (Optional / When Required)

Some YouTube videos require signed-in session cookies. If needed:
1. Export YouTube cookies in Netscape format to `clip-video/cookies.txt` (gitignored), **or**
2. Set the `YTDLP_COOKIES` environment variable to your cookies file path, **or**
3. Pass `--cookies <PATH>` to `tools/run.py`.

> **Never commit, read, or print `cookies.txt`.**

## 6. Verify Installation

Run the unit test suite from inside `clip-video/`:

```powershell
pytest
```

## 7. Quick Start

```powershell
python tools/run.py --url "<YOUTUBE_OR_TWITCH_OR_KICK_URL>" --stage start
```

See [SKILL.md](SKILL.md) for the full workflow and [references/](references/) for detection, style, viral packaging, and verification rules.
