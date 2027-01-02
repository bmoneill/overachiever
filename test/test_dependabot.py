"""Tests for the Dependabot configuration."""

import re
from pathlib import Path

CONFIG = Path(__file__).parent.parent / ".github" / "dependabot.yml"


def test_covers_every_ecosystem() -> None:
    """Python and npm packages, actions and the base image get updates."""
    ecosystems = re.findall(
        r'^  - package-ecosystem: "([^"]+)"$',
        CONFIG.read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    assert sorted(ecosystems) == ["docker", "github-actions", "npm", "pip"]
