# VM Portability & Setup Guide (`science-ai-explainer-videos`)

This skill is **100% self-contained** (it bundles `studio_v3/`, `studio_config.yaml`, OOXML `.docx` templates, `scripts/build_captions_docx.py`, `scripts/upload_gdrive.py`, and the full `tests/` suite) with zero hardcoded machine paths.

---

## Step 1: Copy the Skill Folder to Your VM

Copy the entire `science-ai-explainer-videos/` directory into your agent skills directory:

- **Linux / macOS:** `~/.agents/skills/science-ai-explainer-videos/`
- **Windows:** `%USERPROFILE%\.agents\skills\science-ai-explainer-videos\`

All internal paths resolve dynamically relative to the skill directory.

---

## Step 2: Install Python Dependencies & `ffmpeg`

1. Install **system `ffmpeg` and `ffprobe`** and ensure both are on `PATH`:
   - Ubuntu / Debian: `sudo apt-get update && sudo apt-get install -y ffmpeg`
   - macOS (Homebrew): `brew install ffmpeg`
   - Windows (winget): `winget install Gyan.FFmpeg`
2. Create or activate a Python 3.10–3.13 environment and install the Python packages:
   ```bash
   pip install -r "<this-skill-dir>/requirements.txt"
   ```
3. **Separate TTS virtualenv (optional):** `studio_config.yaml` defaults to `tts_python: auto`, which automatically uses your current Python interpreter when `edge-tts` is installed or detects a local `.venv`. If your TTS/Whisper packages (`edge-tts`, `faster-whisper`, or optional `kokoro`) live in a separate virtualenv, point `studio_v3` to it via an environment variable:
   - Linux / macOS: `export STUDIO_V3_TTS_PYTHON="/path/to/tts-venv/bin/python"`
   - Windows (PowerShell): `$env:STUDIO_V3_TTS_PYTHON = "C:\path\to\tts-venv\Scripts\python.exe"`

---

## Step 3: Optional Google Drive Setup (for Approved Bundle Uploads)

Uploads ONLY run after explicit user approval. Choose **any one** of these three options:

1. **Antigravity Google Drive Plugin (easiest):**
   Enable and sign in to the official Google Drive plugin (`antigravity-plugins-official/plugin/gdrive`) in the Plugins Manager.
2. **`rclone` (recommended for headless Linux/Windows VMs):**
   Install `rclone` and run `rclone config` once to create a Google Drive remote named `gdrive` (or set `GDRIVE_RCLONE_REMOTE` to your remote name). `scripts/upload_gdrive.py` automatically detects `rclone` on `PATH`.
3. **Google Drive Python API (service account or OAuth):**
   ```bash
   pip install google-api-python-client google-auth-oauthlib
   ```
   Then set either:
   - `GOOGLE_APPLICATION_CREDENTIALS=/path/to/service_account.json`, or
   - `GDRIVE_TOKEN_PATH=/path/to/gdrive_token.json` (defaults to `~/.config/studio_v3/gdrive_token.json`).

---

## Verify Your Installation

From any shell (replace `<this-skill-dir>` with the folder path):

```bash
# Linux / macOS
PYTHONPATH="<this-skill-dir>" python -m pytest "<this-skill-dir>/tests" -v
python "<this-skill-dir>/scripts/upload_gdrive.py" --help
```

```powershell
# Windows (PowerShell)
$env:PYTHONPATH = "<this-skill-dir>"
python -m pytest "<this-skill-dir>\tests" -v
python "<this-skill-dir>\scripts\upload_gdrive.py" --help
```
