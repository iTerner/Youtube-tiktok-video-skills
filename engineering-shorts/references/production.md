# Local production

From C:/tiktok_videos_generator_v2 use .venv/Scripts/python.exe, ffmpeg, ffprobe and bridge_pilot/tools/blender-4.5.17-windows-x64/blender.exe. Resolve the skill directory from the loaded SKILL.md. PowerShell examples assume $skill points there and $episode is the absolute episode directory.

## Record before animating

Write speech only to source/takes.txt in UTF-8. Separate continuous takes with blank lines. Use a fresh output directory per attempt.

```powershell
$py = ".venv/Scripts/python.exe"
& $py "$skill/scripts/voice.py" "$episode/source/takes.txt" "$episode/source/voice01" --voice eve
```

The helper uses local Pocket TTS and faster-whisper. Default Eve, temperature 0.56 and seed 77 match the approved opening. Change --voice only on request. Review narration.wav and timing.json. Word tuples contain estimated start frame, end frame and recognized text at 60 fps. Listen at normal speed, correct recognition and timing against speech, check clipped consonants, repeated starts, technical pronunciations and pauses. Revise the script or individual takes and rebuild timings as needed. If short, add a useful demonstration. Never pad to length or stretch the voice. Copy the chosen narration to the episode root and derive SRT from corrected cues.

## Build the film

Inspect bridge_pilot/Bridge-Crossing-Eve.mp4, especially 0–8.35s for clarity and 41.92–58.97s for detailed shading. Earlier README commands and the audio.json audition tracks refer to older cuts. Do not run pilot entry points in place. Some execute on import and write fixed paths.

Adapt the relevant functions into episode source files. Use lagoon_scene.py for Blender mesh construction and grouped triangle export, raster.py and lagoon_shader.py for local CPU rendering, crossing.py for the reveal, feature.py for camera and caption helpers, lagoon.py for animated geometry and shading, sound.py for synthesis and crossing_edit.py for assembly. Replace pilot geometry, hardcoded paths, effects and timing. An episode-specific Blender scene and direct Blender render is also valid. Render representative frames and a motion test internally, inspect occlusion and legibility, then render distinct frames at 60 fps. Keep caches isolated.

Use a single zero-based frame clock. Each frame spans exactly 800 samples at 48 kHz. Mix the narration and effects to source/master.wav as stereo 16-bit PCM with exactly 800 times the frame count per channel. Check peaks and speech intelligibility. Encode vertical 1080×1920 H.264 yuv420p MP4 with AAC stereo 48 kHz and faststart. Burn in the short captions. Avoid a second visible caption layer when reviewing.

## Check before delivery

```powershell
& $py "$skill/scripts/verify.py" "$episode/final.mp4" "$episode/source/master.wav"
```

Require exit code zero. This checks more than 3600 frames, dimensions, constant frame timestamps, matching track durations, full decode and audio correlation with the mix. It cannot detect duplicated animation or a wrong artistic cue.

Inspect the entire cut with synchronized sound in chronological sections, at normal speed where available. Also inspect frames around every cut, action and caption change against the storyboard. Check silent opening comprehension, continuity, motion smoothness, legibility, visual payoff, audio joins and ending. In quality-report.md record measured results, methods, timecoded findings, fixes and any review gaps. If playback is unavailable, use timed frame sequences and corresponding audio and disclose the sampling. Fix defects internally and repeat checks on the new file before handing over.
