"""Tests for :mod:`src.helpers.platform_icons` and the pages that use it."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from flask.testing import FlaskClient

from src.helpers.platform import PLATFORM_STEAM
from src.helpers.platform_icons import has_platform_icon


@pytest.fixture()
def game_path(
    client: FlaskClient, db_session, make_title, make_achievement
) -> str:
    """The address of a Steam game with an achievement."""
    title = make_title(platform=PLATFORM_STEAM, platform_title_id="42")
    make_achievement(title=title)
    db_session.commit()
    return f"/games/title/{title.id}"


def _render(client: FlaskClient, source: str) -> str:
    """Return the HTML of a call to one of the shared macros."""
    template = '{% import "_macros.html" as ui %}' + source
    with client.application.test_request_context():
        env = client.application.jinja_env
        return " ".join(env.from_string(template).render().split())


def test_icon_can_be_added(icon_dir: Path) -> None:
    """There is no need to restart the site."""
    assert not has_platform_icon("steam")

    (icon_dir / "steam.svg").touch()

    assert has_platform_icon("steam")
    assert not has_platform_icon("xbox")


def test_page_with_icon(
    client: FlaskClient, icon_dir: Path, game_path: str
) -> None:
    """Icons are used where there are some."""
    (icon_dir / "steam.svg").touch()

    page = client.get(game_path).text

    assert page.count('src="/static/steam.svg"') == 2
    assert page.count('alt="Steam"') == 2
    assert "platform-badge" not in page


def test_page_without_icon(
    client: FlaskClient, icon_dir: Path, game_path: str
) -> None:
    """Regression test: pages requested icons that do not exist."""
    page = client.get(game_path).text

    assert "steam.svg" not in page
    # The heading names the platform anyway.
    assert re.findall(r'"platform-badge">(.*?)<', page) == ["Steam"]


def test_locked_platforms_are_named(
    client: FlaskClient, icon_dir: Path
) -> None:
    """Screen readers are told what the colour of a name means."""
    html = _render(client, "{{ ui.platform_icons(['psn'], ['psn']) }}")

    assert "platform-badge-locked" in html
    assert re.sub(r"<[^>]+>", "", html).strip() == "PlayStation (locked)"


def test_name_is_not_repeated(client: FlaskClient, icon_dir: Path) -> None:
    """Nothing is left of an icon whose name is next to it."""
    html = _render(client, "{{ ui.platform_icons(['psn'], named=true) }}")

    assert html == ""
