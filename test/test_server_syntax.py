"""Check that the code the server runs parses on its Python version."""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

# The oldest Python the app is deployed on.
SERVER_PYTHON = (3, 13)

SOURCES = sorted(
    path for folder in ("src", "scripts") for path in (ROOT / folder).rglob("*.py")
)


@pytest.mark.parametrize(
    "path", SOURCES, ids=lambda path: path.relative_to(ROOT).as_posix()
)
def test_source_parses_on_server_python(path: Path) -> None:
    """Every deployed module uses only syntax the server understands."""
    ast.parse(
        path.read_text(encoding="utf-8"),
        filename=str(path),
        feature_version=SERVER_PYTHON,
    )
