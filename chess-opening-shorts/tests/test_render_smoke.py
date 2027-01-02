import json
import subprocess
import numpy as np
import soundfile as sf
from chess_videos.v2.pipeline.script_schema import (
    TimelineBanner,
    TimelineCaption,
    TimelineDoc,
    TimelineMove,
    TimelineSfx,
)
from chess_videos.v2.pipeline.mix import mix_audio
from chess_videos.v2.pipeline.render import render_video


def test_smoke_render_2s_1080p60_mp4(tmp_path):
    sr = 48000
    voice_wav = tmp_path / "voice.wav"
    t = np.linspace(0, 2.0, 2 * sr, endpoint=False)
    sf.write(str(voice_wav), (0.2 * np.sin(2 * np.pi * 220 * t)).astype(np.float32), sr)

    tl = TimelineDoc(
        duration=2.0,
        fps=60,
        theme="steel_blue",
        perspective="white",
        initial_fen="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        moves=[
            TimelineMove(
                t_cue=0.2,
                t_start=0.4,
                t_end=0.7,
                san="e4",
                uci="e2e4",
                from_sq="e2",
                to_sq="e4",
                piece="p",
                color="white",
                fen_after="rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
            )
        ],
        captions=[
            TimelineCaption(
                t_start=0.0,
                t_end=1.2,
                words=[{"text": "Push", "color": "black"}, {"text": "e4.", "color": "yellow"}],
            )
        ],
        banners=[
            TimelineBanner(
                t_start=0.3,
                t_end=1.8,
                text="QUICK CHECKMATE TRAP",
                color="yellow",
                slot="top",
            )
        ],
        sfx=[TimelineSfx(t=0.7, kind="move")],
        endcard_start=1.6,
    )
    tl_path = tmp_path / "timeline.json"
    tl_path.write_text(tl.model_dump_json(), encoding="utf-8")
    m4a_path = tmp_path / "mixed.m4a"
    mix_audio(voice_wav, tl, m4a_path, music_dir=tmp_path / "none")

    out_mp4 = tmp_path / "smoke.mp4"
    render_video(tl_path, m4a_path, out_mp4)
    assert out_mp4.exists() and out_mp4.stat().st_size > 20_000

    probe = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(out_mp4)],
            text=True,
        )
    )
    v = next(s for s in probe["streams"] if s["codec_type"] == "video")
    a = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    assert int(v["width"]) == 1080 and int(v["height"]) == 1920
    assert v["r_frame_rate"] == "60/1"
    assert int(v["nb_frames"]) == 120
    assert a["codec_name"] == "aac"
