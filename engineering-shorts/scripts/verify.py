"""Check a finished render against its pre-encode stereo master."""
import argparse, json, subprocess as sp, wave
import numpy as np

p = argparse.ArgumentParser()
p.add_argument("video")
p.add_argument("master")
args = p.parse_args()

def check(ok, msg):
    if not ok:
        raise SystemExit("FAIL " + msg)

def probe(*opts):
    return json.loads(sp.check_output(["ffprobe","-v","error","-of","json",*opts,args.video]))

streams = probe("-show_streams")["streams"]
def track(kind):
    found = [s for s in streams if s["codec_type"] == kind]
    check(len(found)==1, "expected one "+kind+" track")
    return found[0]

v,a = track("video"),track("audio")
check((v["width"],v["height"],v["avg_frame_rate"])==(1080,1920,"60/1"),"expected 1080x1920 at 60 fps")
check(a["sample_rate"]=="48000" and a["channels"]==2,"expected 48 kHz stereo")
pts = sorted(float(q["pts_time"]) for q in probe("-select_streams","v","-show_packets",
    "-show_entries","packet=pts_time")["packets"])
n = len(pts)
check(n>3600 and n==int(v["nb_frames"]), "need more than 3600 frames")
check(max(abs(t-i/60) for i,t in enumerate(pts))<.00001,"irregular frame timestamps")
for s in [v,a]:
    check(float(s["start_time"])==0 and abs(float(s["duration"])-n/60)<.0011,"track offset or duration mismatch")
with wave.open(args.master,"rb") as w:
    check(w.getparams()[:4]==(2,2,48000,n*800),"need a matching stereo 16-bit PCM master")
    ref = np.frombuffer(w.readframes(n*800),"<i2").reshape(-1,2)
cmd = ["ffmpeg","-v","error","-xerror","-i",args.video]
sp.run(cmd+["-map","0:v:0","-f","null","-"],check=True)
actual = np.frombuffer(sp.check_output(cmd+["-vn","-f","s16le","-"]),"<i2").reshape(-1,2)
check(len(actual)>=len(ref),"short audio decode")
scores = []
for pos in range(0,len(ref),24000):
    x = ref[pos:pos+24000].astype(float).ravel()
    y = actual[pos:min(pos+24000,len(ref))].astype(float).ravel()
    if np.std(x)>80:
        scores.append(float(np.corrcoef(x,y)[0,1]))
check(scores and all(r>.90 for r in scores),"silent master or audio mismatch. Inspect sync and mix")
print(f"PASS 1080x1920 60 fps, {n} frames, {n/60:.3f}s, full video decode, minimum active audio correlation {min(scores):.4f}")
