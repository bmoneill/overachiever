"""Tests for the script that starts the compressor and the web server."""

import shutil
import subprocess
import time
from pathlib import Path

START_SCRIPT = Path(__file__).parent.parent / "start.sh"

# Records each call with the compressor settings that it inherits.
STUB = """#!/bin/sh
echo "$(basename "$0") $* [$COMPRESSOR_WORKERS $COMPRESSOR_PORT]" >> "$LOG"
"""


def run_start(
    tmp_path: Path, env: dict[str, str] | None = None, venv: bool = False
) -> list[str]:
    """Run a copy of the script with stand-ins for the programs it starts.

    Args:
        tmp_path: An empty directory.
        env: Additional environment variables.
        venv: Whether the repository has a virtual environment.

    Returns:
        The commands the script ran, in alphabetical order.
    """
    repo = tmp_path / "repo"
    bin_dir = tmp_path / "bin"
    repo.mkdir()
    bin_dir.mkdir()
    shutil.copy(START_SCRIPT, repo / "start.sh")
    for name in ("python", "gunicorn"):
        (bin_dir / name).write_text(STUB, encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    if venv:
        activate = repo / ".venv" / "bin" / "activate"
        activate.parent.mkdir(parents=True)
        activate.write_text('echo "activated" >> "$LOG"\n', encoding="utf-8")

    log = tmp_path / "calls.log"
    subprocess.run(
        ["bash", str(repo / "start.sh")],
        cwd=tmp_path,
        env={
            "PATH": f"{bin_dir}:/usr/bin:/bin",
            "LOG": str(log),
            **(env or {}),
        },
        check=True,
    )

    # The compressor runs in the background and may still be writing.
    expected = 3 if venv else 2
    deadline = time.monotonic() + 5
    while True:
        calls = log.read_text(encoding="utf-8").splitlines()
        if len(calls) >= expected or time.monotonic() > deadline:
            return sorted(calls)
        time.sleep(0.01)


def test_defaults(tmp_path: Path) -> None:
    """Without a virtual environment, as in Docker, both programs start."""
    assert run_start(tmp_path) == [
        "gunicorn --bind 0.0.0.0:8001 --workers 2 --threads 4 "
        "--worker-class gthread --no-control-socket src:app [4 ]",
        "python -m scripts.image_compressor [4 ]",
    ]


def test_environment_overrides_defaults(tmp_path: Path) -> None:
    """Every setting can be changed without editing the script."""
    env = {
        "GUNICORN_BIND": "127.0.0.1:9000",
        "GUNICORN_WORKERS": "1",
        "GUNICORN_THREADS": "8",
        "COMPRESSOR_WORKERS": "3",
        "COMPRESSOR_PORT": "9801",
    }

    assert run_start(tmp_path, env) == [
        "gunicorn --bind 127.0.0.1:9000 --workers 1 --threads 8 "
        "--worker-class gthread --no-control-socket src:app [3 9801]",
        "python -m scripts.image_compressor [3 9801]",
    ]


def test_activates_virtual_environment(tmp_path: Path) -> None:
    """The virtual environment of the repository is used if there is one."""
    assert "activated" in run_start(tmp_path, venv=True)
