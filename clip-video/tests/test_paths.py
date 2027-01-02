from pathlib import Path

from tools.paths import ROOT as TOOLS_ROOT, output_root, work_root, ensure_runtime_dirs

ROOT = Path(__file__).resolve().parents[1]


def test_roots_live_under_clipping_streamers():
    assert TOOLS_ROOT == ROOT
    assert output_root() == ROOT / "output"
    assert work_root() == ROOT / "work"


def test_ensure_runtime_dirs_creates_output_and_work(tmp_path, monkeypatch):
    monkeypatch.setattr("tools.paths.ROOT", tmp_path)
    ensure_runtime_dirs()
    assert (tmp_path / "output").is_dir()
    assert (tmp_path / "work").is_dir()


def test_pictures_and_the_face_model_load_from_a_hebrew_folder(tmp_path, monkeypatch):
    import shutil

    from PIL import Image

    import tools.layout as layout

    folder = tmp_path / "גיא's clips"
    folder.mkdir()
    shutil.copyfile(layout.YUNET_MODEL_PATH, folder / "model.onnx")
    monkeypatch.setattr(layout, "YUNET_MODEL_PATH", folder / "model.onnx")
    monkeypatch.setattr(layout, "_DETECTOR", None)
    Image.new("RGB", (320, 180), "gray").save(folder / "frame.jpg")
    assert layout.read_image(folder / "frame.jpg").shape == (180, 320, 3)
    assert layout.detect_facecam(folder / "frame.jpg") is None
    assert layout._DETECTOR is not None
