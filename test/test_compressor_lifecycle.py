"""Tests that the image compressor stops together with gunicorn.

They run the real start script and compressor.  Only gunicorn is replaced, by a
program that does nothing until it is stopped.
"""

from __future__ import annotations

import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent

Start = Callable[[], subprocess.Popen]


def _is_listening(port: int) -> bool:
    """Return whether something accepts connections on ``port``."""
    try:
        socket.create_connection(("127.0.0.1", port), 1).close()
    except OSError:
        return False
    return True


def _wait_until(condition: Callable[[], bool]) -> bool:
    """Return whether ``condition`` becomes true within some seconds."""
    deadline = time.monotonic() + 15
    while not condition():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True


@pytest.fixture()
def port() -> int:
    """A port that is not in use."""
    with socket.create_server(("127.0.0.1", 0)) as server:
        return server.getsockname()[1]


@pytest.fixture()
def start(tmp_path: Path, port: int) -> Iterator[Start]:
    """Return a function that runs the start script with a free port."""
    # A copy, since a virtual environment in the repository would be activated.
    repo = tmp_path / "repo"
    repo.mkdir()
    shutil.copy(ROOT / "start.sh", repo)
    (repo / "scripts").symlink_to(ROOT / "scripts")

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, command in (
        ("python", f'"{sys.executable}" "$@"'),
        ("gunicorn", "sleep 60"),
    ):
        (bin_dir / name).write_text(
            f"#!/bin/sh\nexec {command}\n", encoding="utf-8"
        )
        (bin_dir / name).chmod(0o755)

    processes: list[subprocess.Popen] = []

    def run() -> subprocess.Popen:
        """Run the script, whose process turns into gunicorn."""
        process = subprocess.Popen(
            ["bash", str(repo / "start.sh")],
            env={
                **os.environ,
                "PATH": f"{bin_dir}:/usr/bin:/bin",
                "COMPRESSOR_PORT": str(port),
            },
            stderr=subprocess.DEVNULL,
            # The compressor can then be cleaned up with the script.
            start_new_session=True,
        )
        processes.append(process)
        return process

    yield run

    for process in processes:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass  # Everything has ended already.
        process.wait()


@pytest.mark.parametrize("stop_signal", [signal.SIGTERM, signal.SIGKILL])
def test_compressor_stops_with_gunicorn(
    start: Start, port: int, stop_signal: signal.Signals
) -> None:
    """Regression test: the compressor kept running, and kept its port."""
    process = start()
    assert _wait_until(lambda: _is_listening(port))

    process.send_signal(stop_signal)
    process.wait()

    assert _wait_until(lambda: not _is_listening(port))


def test_restart_right_after_a_crash(start: Start, port: int) -> None:
    """The new compressor waits for the port instead of giving up."""
    process = start()
    assert _wait_until(lambda: _is_listening(port))
    process.kill()
    process.wait()

    new_process = start()

    # The old compressor may still answer, but not for this long.
    time.sleep(2)
    assert _wait_until(lambda: _is_listening(port))
    new_process.terminate()
    new_process.wait()
    assert _wait_until(lambda: not _is_listening(port))


def test_compressor_runs_on_its_own(port: int) -> None:
    """Without the start script, it runs until it is stopped."""
    environment = {**os.environ, "COMPRESSOR_PORT": str(port)}
    environment.pop("COMPRESSOR_PARENT_PID", None)
    with subprocess.Popen(
        [sys.executable, "-m", "scripts.image_compressor"],
        cwd=ROOT,
        env=environment,
        stderr=subprocess.DEVNULL,
    ) as process:
        assert _wait_until(lambda: _is_listening(port))
        time.sleep(1)
        assert process.poll() is None
        process.terminate()
        assert process.wait(10) == 0
