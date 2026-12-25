"""Tests for how the lists of games and achievements load their images."""

from __future__ import annotations

from pathlib import Path

import pytest
from flask.testing import FlaskClient

SRC = Path(__file__).parent.parent / "src"


def test_scripts_do_not_load_images() -> None:
    """Images with only a ``data-src`` would stay empty.

    A script used to copy the address to ``src``, which browsers do not need
    anymore to load images only when they become visible.
    """
    files = [*SRC.glob("templates/*.html"), *SRC.glob("static/*.js")]
    assert len(files) > 10
    assert [f.name for f in files if "data-src" in f.read_text()] == []


@pytest.mark.parametrize("path", ["/games", "/games/title/1"])
def test_images_load_when_visible(
    client: FlaskClient, db_session, make_title, make_achievement, path: str
) -> None:
    """The browser is told the address, and to wait until it is needed."""
    title = make_title(platform=1, image_url="/static/img/cover")
    make_achievement(title=title, image_url="/static/img/cover")
    db_session.commit()

    page = " ".join(client.get(path).text.split())

    assert 'loading="lazy" src="/static/img/cover"' in page
