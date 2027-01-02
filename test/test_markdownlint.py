"""Tests for the Markdown linting configuration and workflow."""

import json
import re
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parent.parent
CONFIG = ROOT / ".markdownlint-cli2.jsonc"
WORKFLOW = ROOT / ".github" / "workflows" / "markdownlint.yml"


def load_config() -> dict[str, Any]:
    """Return the linter's configuration, without its comment lines."""
    text = CONFIG.read_text(encoding="utf-8")
    return json.loads(re.sub(r"^\s*//.*$", "", text, flags=re.MULTILINE))


@pytest.mark.parametrize("rule", ["MD033", "MD041"])
def test_allows_html(rule: str) -> None:
    """Neither inline HTML nor an opening HTML banner is a violation."""
    assert load_config()["config"][rule] is False


@pytest.mark.parametrize(
    "setting",
    ["line_length", "heading_line_length", "code_block_line_length"],
)
def test_limits_lines_to_100_characters(setting: str) -> None:
    """Text, headings and code blocks have the same line length limit."""
    assert load_config()["config"]["MD013"][setting] == 100


def test_lints_every_markdown_file() -> None:
    """Markdown files in every directory are linted."""
    assert load_config()["globs"] == ["**/*.md"]


def test_skips_vendored_and_ignored_files() -> None:
    """Installed packages and files that Git ignores are not linted."""
    config = load_config()

    assert "**/node_modules/**" in config["ignores"]
    assert config["gitignore"] is True


def test_runs_on_pull_requests_and_the_default_branch() -> None:
    """The workflow checks pull requests and pushes to main."""
    text = WORKFLOW.read_text(encoding="utf-8")

    for event in ("push", "pull_request"):
        assert f"  {event}:\n    branches: [main, testing]\n" in text
    assert "uses: DavidAnson/markdownlint-cli2-action@" in text
