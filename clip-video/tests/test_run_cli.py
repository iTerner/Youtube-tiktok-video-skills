import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "tools" / "run.py"


def test_run_help_works_from_repo_root():
    result = subprocess.run(
        [sys.executable, str(RUN), "--help"],
        cwd=str(ROOT.parents[0]),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "--stage" in result.stdout


def test_run_help_works_from_skill_root():
    result = subprocess.run(
        [sys.executable, str(RUN), "--help"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0


def test_run_help_lists_orchestrated_stages():
    result = subprocess.run(
        [sys.executable, str(RUN), "--help"],
        cwd=str(ROOT.parents[0]),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "start" in result.stdout
    assert "finish-keep" in result.stdout
    assert "finish" in result.stdout
    assert "ingest" in result.stdout
    assert "package" in result.stdout


def test_finish_without_kept_count_fails():
    result = subprocess.run(
        [sys.executable, str(RUN), "--url", "https://youtu.be/dQw4w9WgXcQ", "--stage", "finish", "--work", "w", "--output", "o"],
        cwd=str(ROOT.parents[0]),
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "Pass --kept-count." in (result.stderr + result.stdout)
    assert "runtime:" in result.stderr



def test_output_with_hebrew_letters_goes_through_an_old_windows_pipe(tmp_path):
    import os

    output = tmp_path / "גיא"
    work = tmp_path / "work"
    work.mkdir()
    done = subprocess.run(
        [
            sys.executable, str(Path(__file__).resolve().parents[1] / "tools" / "run.py"),
            "--url", "https://youtu.be/dQw4w9WgXcQ", "--stage", "finish",
            "--work", str(work), "--output", str(output), "--kept-count", "0",
        ],
        capture_output=True,
        env={**os.environ, "PYTHONIOENCODING": "cp1252"},
    )
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    assert "גיא" in done.stdout.decode("utf-8")
