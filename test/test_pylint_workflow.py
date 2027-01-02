"""Tests for the Python versions that the Pylint workflow lints on."""

import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"


def matrix_versions(name: str) -> list[str]:
    """Return the Python versions in the matrix of the named workflow."""
    text = (WORKFLOWS / name).read_text(encoding="utf-8")
    match = re.search(r"python-version: \[(.+)\]", text)
    assert match is not None

    return re.findall(r'"([\d.]+)"', match.group(1))


def test_lints_the_docker_image_version() -> None:
    """The Docker image's Python version is linted."""
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    match = re.search(r"^FROM python:([\d.]+)-slim", dockerfile, re.MULTILINE)
    assert match is not None

    assert match.group(1) in matrix_versions("pylint.yml")


def test_lints_every_tested_version() -> None:
    """Pylint and Pytest run on the same Python versions."""
    assert matrix_versions("pylint.yml") == matrix_versions("pytest.yml")
