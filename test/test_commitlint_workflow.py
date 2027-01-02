"""Tests for the Commitlint workflow, its script and its rules."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
COMMITLINT = ROOT / ".github" / "commitlint"
SCRIPT = COMMITLINT / "check.sh"
BINARY = COMMITLINT / "node_modules" / ".bin" / "commitlint"
WORKFLOW = ROOT / ".github" / "workflows" / "commitlint.yml"


def git(repo: Path, *args: str) -> str:
    """Run Git in repo, without the settings and hooks of this machine."""
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t.test", *args],
        cwd=repo,
        env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull},
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def commit(repo: Path, message: str) -> str:
    """Add an empty commit and return its hash."""
    git(repo, "commit", "--allow-empty", "-m", message)

    return git(repo, "rev-parse", "HEAD")


@pytest.fixture(name="history")
def fixture_history(tmp_path: Path) -> tuple[Path, str, str]:
    """A repository with two branches merged after its first commit.

    Returns:
        The repository, its first commit and its merge commit.
    """
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    first = commit(repo, "feat: first")
    git(repo, "switch", "-c", "side")
    commit(repo, "fix: side")
    git(repo, "switch", "main")
    commit(repo, "docs: main")
    git(repo, "merge", "--no-ff", "side", "-m", "Merge branch 'side'")

    return repo, first, git(repo, "rev-parse", "HEAD")


def run_check(
    repo: Path, env: dict[str, str], reject: str = "no such text"
) -> tuple[int, list[str]]:
    """Run check.sh with a stand-in for commitlint.

    Args:
        repo: The repository to check.
        env: The variables that the workflow would set.
        reject: The stand-in fails for messages that contain this.

    Returns:
        The script's exit status, and the first line of each message that was
        checked.
    """
    log = repo / "log"
    log.write_text("", encoding="utf-8")
    stub = repo / "commitlint"
    stub.write_text(
        "#!/usr/bin/env bash\n"
        "message=$(cat)\n"
        f'head -n 1 <<< "$message" >> "{log}"\n'
        f'[[ $message != *"{reject}"* ]]\n',
        encoding="utf-8",
    )
    stub.chmod(0o755)
    result = subprocess.run(
        [str(SCRIPT)],
        cwd=repo,
        env={"PATH": os.environ["PATH"], "COMMITLINT": str(stub), **env},
        check=False,
    )

    return result.returncode, log.read_text(encoding="utf-8").splitlines()


@pytest.mark.parametrize(
    ("reject", "status"),
    [("no such text", 0), ("fix: side", 1), ("feat: title", 1)],
)
def test_pull_request_checks_commits_and_title(
    history: tuple[Path, str, str], reject: str, status: int
) -> None:
    """All are checked, except merges, and the title is not run as code."""
    repo, first, merge = history
    env = {
        "PR_NUMBER": "7",
        "PR_TITLE": "feat: title $(false) `false`",
        "BASE_SHA": first,
        "HEAD_SHA": merge,
    }

    result, checked = run_check(repo, env, reject)

    assert result == status
    assert sorted(checked[:-1]) == ["docs: main", "fix: side"]
    assert checked[-1] == "feat: title $(false) `false` (#7)"


def test_push_checks_the_new_commits(history: tuple[Path, str, str]) -> None:
    """The commits before the old tip are not checked."""
    repo, first, merge = history

    _, checked = run_check(repo, {"BEFORE_SHA": first, "AFTER_SHA": merge})

    assert sorted(checked) == ["docs: main", "fix: side"]


def test_push_without_new_commits_passes(
    history: tuple[Path, str, str],
) -> None:
    """An empty range has nothing to check."""
    repo, _, merge = history

    result = run_check(repo, {"BEFORE_SHA": merge, "AFTER_SHA": merge})

    assert result == (0, [])


def test_push_without_the_old_tip(history: tuple[Path, str, str]) -> None:
    """Without an old tip, only what the last commit added is checked."""
    repo, _, _ = history
    last = commit(repo, "ci: last")

    _, checked = run_check(repo, {"BEFORE_SHA": "0" * 40, "AFTER_SHA": last})

    assert checked == ["ci: last"]


def test_unknown_commit_fails(history: tuple[Path, str, str]) -> None:
    """A range that Git cannot read does not pass."""
    repo, first, _ = history

    result, _ = run_check(repo, {"BEFORE_SHA": first, "AFTER_SHA": "0" * 40})

    assert result == 1


def test_workflow_runs_the_script_when_a_title_changes() -> None:
    """The workflow fetches the history and reruns on edits."""
    text = WORKFLOW.read_text(encoding="utf-8")

    assert "types: [opened, reopened, synchronize, edited]" in text
    assert "fetch-depth: 0" in text
    assert "run: .github/commitlint/check.sh" in text


@pytest.mark.skipif(
    not BINARY.exists() or shutil.which("node") is None,
    reason="commitlint is not installed",
)
@pytest.mark.parametrize(
    ("message", "valid"),
    [
        ("feat: add a page", True),
        ("chore(deps): Bump x from 1 to 2\n\n" + "y" * 120, True),
        ("feat!: drop a page", True),
        ("Add a page", False),
        ("feature: add a page", False),
        ('Revert "feat: add a page"', False),
        ("fixup! feat: add a page", False),
        ("feat: " + "x" * 100, False),
    ],
)
def test_rules(message: str, valid: bool) -> None:
    """The configured rules accept and reject the expected messages."""
    result = subprocess.run(
        [str(BINARY), "--config", str(COMMITLINT / "commitlint.config.mjs")],
        input=message,
        text=True,
        capture_output=True,
        check=False,
    )

    assert (result.returncode == 0) is valid, result.stdout
