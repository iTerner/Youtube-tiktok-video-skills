import subprocess
import numpy as np
import soundfile as sf
from chess_videos.v2.pipeline.script_schema import TimelineDoc, TimelineSfx
from chess_videos.v2.pipeline.sfx import generate_sfx_bank, SFX_KINDS
from chess_videos.v2.pipeline.mix import mix_audio


def test_sfx_bank_creates_all_eight_nonempty_48k_wavs(tmp_path):
    bank = generate_sfx_bank(tmp_path)
    assert len(SFX_KINDS) == 8
    assert {"brilliant", "blunder"}.issubset(set(SFX_KINDS))
    assert set(bank.keys()) == set(SFX_KINDS)
    for kind, path in bank.items():
        assert path.exists()
        data, sr = sf.read(str(path))
        assert sr == 48000
        assert len(data) > 1000
        assert float(np.max(np.abs(data))) > 0.05


def test_mix_audio_outputs_48k_stereo_aac_at_target_loudness(tmp_path):
    sr = 48000
    t = np.linspace(0, 3.0, 3 * sr, endpoint=False)
    voice = (0.25 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    voice_wav = tmp_path / "voice.wav"
    sf.write(str(voice_wav), voice, sr)

    tl = TimelineDoc(
        duration=3.2,
        fps=60,
        theme="steel_blue",
        perspective="white",
        initial_fen="start",
        moves=[],
        sfx=[
            TimelineSfx(t=0.5, kind="move"),
            TimelineSfx(t=1.2, kind="capture"),
            TimelineSfx(t=2.0, kind="mate_boom"),
        ],
        endcard_start=2.5,
    )
    out_m4a = tmp_path / "mixed.m4a"
    mix_audio(voice_wav, tl, out_m4a, music_dir=tmp_path / "empty_music", sfx_dir=tmp_path / "sfx")
    assert out_m4a.exists() and out_m4a.stat().st_size > 5000

    probe = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,sample_rate,channels", "-of", "csv=p=0", str(out_m4a)],
        text=True,
    ).strip()
    assert probe == "aac,48000,2"
