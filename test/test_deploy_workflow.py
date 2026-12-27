"""Tests for the script that the Deploy workflow runs on the server."""

import subprocess
import textwrap
from pathlib import Path

import pytest

WORKFLOW = Path(__file__).parent.parent / ".github" / "workflows" / "deploy.yml"

# Records each call, and fails the one whose name is in $FAIL.
STUB = """#!/bin/sh
name=$(basename "$0")
echo "$name $*" >> "$LOG"
[ "$name" != "$FAIL" ]
"""


def deploy_script() -> str:
    """Return the shell script of the workflow's ``script: |`` block."""
    block = WORKFLOW.read_text(encoding="utf-8").split("script: |\n", 1)[1]
    return textwrap.dedent(block)


def run_deploy(tmp_path: Path, fail: str = "") -> tuple[int, list[str]]:
    """Run the deploy script with stand-ins for the server's commands.

    Args:
        tmp_path: An empty directory that serves as the server's home.
        fail: Name of the command that should fail, if any.

    Returns:
        The script's exit status and the commands it ran.
    """
    bin_dir = tmp_path / "bin"
    venv_bin = tmp_path / "overachiever" / ".venv" / "bin"
    for path in (bin_dir / "git", bin_dir / "sudo", venv_bin / "pip"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(STUB, encoding="utf-8")
        path.chmod(0o755)
    log = tmp_path / "calls.log"
    result = subprocess.run(
        ["bash", "-c", deploy_script()],
        cwd=tmp_path,
        env={"PATH": f"{bin_dir}:/usr/bin:/bin", "LOG": str(log), "FAIL": fail},
        check=False,
    )
    return result.returncode, log.read_text(encoding="utf-8").splitlines()


def test_installs_requirements_before_reload(tmp_path: Path) -> None:
    """New dependencies are installed after the pull and before the reload."""
    status, calls = run_deploy(tmp_path)

    assert status == 0
    assert calls == [
        "git stash",
        "git pull --force origin main",
        "pip install -r requirements.txt",
        "sudo reload-overachiever",
    ]


@pytest.mark.parametrize("fail", ["git", "pip"])
def test_failure_does_not_reload(tmp_path: Path, fail: str) -> None:
    """A failed pull or install leaves the running app alone."""
    status, calls = run_deploy(tmp_path, fail)

    assert status != 0
    assert "sudo reload-overachiever" not in calls
