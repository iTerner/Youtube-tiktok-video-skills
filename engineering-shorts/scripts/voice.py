"""Synthesize one continuous take per paragraph and align on the 60 fps clock."""
from pathlib import Path
import argparse, os, sys, subprocess, json, wave

p = argparse.ArgumentParser()
p.add_argument("takes", type=Path, help="UTF-8 speech only, blank lines separate takes")
p.add_argument("out", type=Path, help="New directory")
p.add_argument("--voice", default="eve")
p.add_argument("--seed", type=int, default=77)
p.add_argument("--pilot", type=Path, default=Path("C:/tiktok_videos_generator_v2/bridge_pilot"))
a = p.parse_args()
os.environ["HF_HUB_OFFLINE"] = "1"
sys.path.insert(0, str((a.pilot/"tools/pocketlib").resolve()))
import numpy as np
import torch
import soundfile as sf
from pocket_tts import TTSModel

lines = [" ".join(s.split()) for s in a.takes.read_text(encoding="utf-8-sig").split("\n\n") if s.strip()]
if not lines:
    p.error("Empty script")
a.out.mkdir(parents=True, exist_ok=False)
torch.set_num_threads(3)
model = TTSModel.load_model(temp=.56)
chunks = []
for i, line in enumerate(lines):
    state = model.get_state_for_audio_prompt(a.voice)
    torch.manual_seed(a.seed)
    x = model.generate_audio(state, line).flatten().detach().cpu().numpy()
    x *= .9 / max(abs(x))
    left, right = np.flatnonzero(abs(x) > .006)[[0,-1]]
    path = a.out/f"take-{i+1:02}.wav"
    sf.write(path, x[max(0,left-2640):right+4200], model.sample_rate)
    raw = subprocess.check_output(["ffmpeg","-v","error","-i",str(path),"-af",
        "highpass=f=62,loudnorm=I=-17:TP=-2:LRA=8","-ar","48000","-ac","1","-f","s16le","-"])
    chunks.append(np.frombuffer(raw, "<i2"))
del model
from faster_whisper import WhisperModel
m = WhisperModel("base.en", device="cpu", compute_type="int8", cpu_threads=4, local_files_only=True)
timeline = []
frame = 0
with wave.open(str(a.out/"narration.wav"),"wb") as out:
    out.setparams((1,2,48000,0,"NONE",""))
    for i, x in enumerate(chunks):
        segments, _ = m.transcribe(x[::3].astype("f")/32768, language="en", word_timestamps=True)
        words = [[frame+round(w.start*60),frame+round(w.end*60),w.word.strip()]
                 for seg in segments for w in seg.words]
        count = (len(x)+799)//800 + (6 if i+1 < len(chunks) else 0)
        out.writeframes(np.pad(x,(0,count*800-len(x))).tobytes())
        timeline.append(dict(start=frame, end=frame+count, text=lines[i], words=words))
        frame += count
result = dict(voice=a.voice, seed=a.seed, fps=60, frames=frame, takes=timeline)
(a.out/"timing.json").write_text(json.dumps(result,indent=2),encoding="utf8")
print(frame, "frames,", round(frame/60,3), "seconds")
