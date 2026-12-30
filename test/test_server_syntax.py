"""Check that the code parses on the oldest Python version we support."""

import ast
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

SOURCES = sorted(
    path
    for folder in ("src", "scripts", "test")
    for path in (ROOT / folder).rglob("*.py")
)


def oldest_python() -> tuple[int, int]:
    """Return the version that pyproject.toml declares, such as (3, 13)."""
    config = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
    target = config["tool"]["ruff"]["target-version"]
    return int(target[2]), int(target[3:])


@pytest.mark.parametrize(
    "path", SOURCES, ids=lambda path: path.relative_to(ROOT).as_posix()
)
def test_source_parses_on_oldest_python(path: Path) -> None:
    """Every module uses only syntax the server understands."""
    ast.parse(
        path.read_text(encoding="utf-8"),
        filename=str(path),
        feature_version=oldest_python(),
    )
