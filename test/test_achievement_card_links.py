"""Tests for achievement cards that link to the achievement's guides."""

from __future__ import annotations

import re
from types import SimpleNamespace
from typing import Iterator
from unittest.mock import MagicMock, patch

import pytest
from flask.testing import FlaskClient

from src.helpers.platform import PLATFORM_STEAM
from src.models.guide import Guide

PUBLIC_PATH = "/guides/steam/T1/achievement/7"


@pytest.fixture(autouse=True)
def mock_sync() -> Iterator[MagicMock]:
    """Keep the pages from contacting the platforms."""
    with patch("src.routes.games.sync_title_achievements") as mock:
        yield mock


@pytest.fixture()
def game(
    db_session,
    auth_user,
    make_title,
    make_achievement,
    make_user_title,
    make_user_achievement,
    make_pinned_achievement,
) -> SimpleNamespace:
    """A game of the logged-in user with a pinned, unlocked achievement."""
    title = make_title(platform=PLATFORM_STEAM, platform_title_id="T1")
    achievement = make_achievement(title=title, achievement_id="7")
    make_user_title(user=auth_user, title=title)
    make_user_achievement(user=auth_user, achievement=achievement)
    make_pinned_achievement(user=auth_user, achievement=achievement)
    db_session.commit()
    return SimpleNamespace(
        title=title,
        user_path=(
            f"/games/{auth_user.username}/steam/T1/achievement/7/guides"
        ),
    )


def _card_links(html: str) -> list[str]:
    """Return the targets of the links that cover a whole card."""
    return re.findall(r'class="card-link"\s+href="([^"]*)"', html)


def test_all_games_card(client: FlaskClient, game) -> None:
    """The card of a game without a player links to the public page."""
    page = client.get(f"/games/title/{game.title.id}").text

    assert _card_links(page) == [PUBLIC_PATH]
    assert "has-card-link" in page


def test_player_game_card(auth_client: FlaskClient, auth_user, game) -> None:
    """The card links to the guides, and has no button for them."""
    page = auth_client.get(f"/games/{auth_user.username}/steam/T1").text

    assert _card_links(page) == [game.user_path]
    assert page.count(f'href="{game.user_path}"') == 1


def test_profile_cards(auth_client: FlaskClient, auth_user, game) -> None:
    """The showcase and the recent achievements link to the guides."""
    page = auth_client.get(f"/profile/{auth_user.username}").text

    # The pinned achievement is listed again under the recent ones.
    assert _card_links(page) == [game.user_path, game.user_path]
    assert page.count('class="row has-card-link"') == 2


def test_edited_showcase_is_not_a_link(
    auth_client: FlaskClient, auth_user, game
) -> None:
    """Items that are dragged and removed do not lead elsewhere."""
    page = auth_client.get(f"/profile/{auth_user.username}/edit").text

    assert _card_links(page) == []


def test_public_page_for_visitors(client: FlaskClient, game) -> None:
    """Visitors can read the guides, and get back to the game."""
    response = client.get(PUBLIC_PATH)

    assert response.status_code == 200
    assert f'href="/games/title/{game.title.id}"' in response.text
    assert "Submit a guide" not in response.text


def test_public_page_takes_guides(auth_client: FlaskClient, game) -> None:
    """A guide submitted there brings the user back to the same page."""
    assert f'action="{PUBLIC_PATH}"' in auth_client.get(PUBLIC_PATH).text

    with patch(
        "src.helpers.guide_submission.fetch_url_metadata",
        return_value=(None, None),
    ):
        response = auth_client.post(
            PUBLIC_PATH, data={"url": "https://example.com/guide"}
        )

    assert response.headers["Location"] == PUBLIC_PATH
    assert Guide.query.one().achievement.achievement_id == "7"


def test_public_page_needs_login_to_submit(client: FlaskClient, game) -> None:
    """Visitors cannot submit guides."""
    response = client.post(
        PUBLIC_PATH, data={"url": "https://example.com/guide"}
    )

    assert response.headers["Location"] == "/login"
    assert Guide.query.count() == 0


def test_unknown_achievement(client: FlaskClient, game) -> None:
    """There is no page for an achievement that does not exist."""
    response = client.get("/guides/steam/T1/achievement/missing")

    assert response.status_code == 404
    assert "This achievement was not found." in response.text
