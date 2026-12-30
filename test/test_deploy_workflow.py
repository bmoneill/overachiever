"""Tests for the Deploy workflow and the script it runs on the server."""

import re
import subprocess
import textwrap
from pathlib import Path

import pytest

WORKFLOWS = Path(__file__).parent.parent / ".github" / "workflows"
WORKFLOW = WORKFLOWS / "deploy.yml"

# The checks that have to pass before anything is deployed.
CHECKS = ["pytest", "pylint", "ruff"]

COMMIT = "0123456789abcdef0123456789abcdef01234567"

# Records each call, and fails the one that $FAIL names, such as "git pull".
# "git status" lists the files in $CHANGES as edited.
STUB = """#!/bin/sh
name=$(basename "$0")
echo "$name $*" >> "$LOG"
if [ "$name $1" = "git status" ]; then printf "%s" "$CHANGES"; fi
[ "$name $1" != "$FAIL" ]
"""


def deploy_script() -> str:
    """Return the shell script of the workflow's ``script: |`` block."""
    block = WORKFLOW.read_text(encoding="utf-8").split("script: |\n", 1)[1]
    return textwrap.dedent(block).replace("${{ github.sha }}", COMMIT)


def run_deploy(
    tmp_path: Path, fail: str = "", changes: str = ""
) -> tuple[int, list[str], str]:
    """Run the deploy script with stand-ins for the server's commands.

    Args:
        tmp_path: An empty directory that serves as the server's home.
        fail: The command that should fail, if any, such as "git pull".
        changes: What "git status" prints.

    Returns:
        The script's exit status, the commands it ran and its output.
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
        env={
            "PATH": f"{bin_dir}:/usr/bin:/bin",
            "LOG": str(log),
            "FAIL": fail,
            "CHANGES": changes,
        },
        check=False,
        capture_output=True,
        text=True,
    )
    calls = log.read_text(encoding="utf-8").splitlines()
    return result.returncode, calls, result.stdout


def test_installs_requirements_before_reload(tmp_path: Path) -> None:
    """New dependencies are installed after the pull and before the reload."""
    status, calls, _ = run_deploy(tmp_path)

    assert status == 0
    assert calls == [
        "git status --porcelain --untracked-files=no",
        f"git pull --ff-only origin {COMMIT}",
        "pip install -r requirements.txt",
        "sudo reload-overachiever",
    ]


@pytest.mark.parametrize("fail", ["git status", "git pull", "pip install"])
def test_failure_does_not_reload(tmp_path: Path, fail: str) -> None:
    """A failed pull or install leaves the running app alone."""
    status, calls, _ = run_deploy(tmp_path, fail)

    assert status != 0
    assert calls[-1].startswith(fail)


def test_edits_on_the_server_stop_the_deploy(tmp_path: Path) -> None:
    """They are neither hidden nor overwritten, and the log names the files."""
    status, calls, output = run_deploy(tmp_path, changes=" M start.sh")

    assert status != 0
    assert calls == ["git status --porcelain --untracked-files=no"]
    assert "Not deployed" in output
    assert " M start.sh" in output


def test_waits_for_the_checks() -> None:
    """The server is only updated once the tests and linters have passed."""
    text = WORKFLOW.read_text(encoding="utf-8")

    assert re.findall(r"^    needs: \[(.*)\]$", text, re.M) == [
        ", ".join(CHECKS)
    ]
    # Another branch would pass its own checks, but the server runs main.
    assert "    if: github.ref == 'refs/heads/main'\n" in text


@pytest.mark.parametrize("check", CHECKS)
def test_checks_can_be_called(check: str) -> None:
    """Each job that the deploy waits for runs the workflow it is named after."""
    called = (WORKFLOWS / f"{check}.yml").read_text(encoding="utf-8")

    job = f"  {check}:\n    uses: ./.github/workflows/{check}.yml\n"
    assert job in WORKFLOW.read_text(encoding="utf-8")
    assert "  workflow_call:\n" in called
