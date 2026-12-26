"""Tests for guide submission on the game and achievement guide pages."""

from __future__ import annotations

from typing import Generator
from unittest.mock import MagicMock, patch

import pytest
from flask.testing import FlaskClient

from src.models.guide import Guide

GAME_URL = "/games/testuser/xbox/500/guides"
ACHIEVEMENT_URL = "/games/testuser/xbox/500/achievement/1/guides"


@pytest.fixture(autouse=True)
def existing_achievement(db_session, make_title, make_achievement) -> None:
    """Create the game and achievement that the URLs refer to."""
    title = make_title(platform=1, platform_title_id="500")
    make_achievement(title=title, achievement_id="1")
    db_session.commit()


@pytest.fixture()
def mock_fetch() -> Generator[MagicMock, None, None]:
    """Replace the metadata fetch so no network request is made."""
    with patch(
        "src.routes.games.fetch_url_metadata",
        return_value=("A title", "A description"),
    ) as mock:
        yield mock


@pytest.mark.parametrize("route", [GAME_URL, ACHIEVEMENT_URL])
def test_anonymous_submission_redirects_to_login(
    client: FlaskClient, mock_fetch: MagicMock, route: str
) -> None:
    """Anonymous users are sent to log in and nothing is fetched or saved."""
    response = client.post(route, data={"url": "https://example.com/a"})

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]
    mock_fetch.assert_not_called()
    assert Guide.query.count() == 0


@pytest.mark.parametrize("route", [GAME_URL, ACHIEVEMENT_URL])
def test_non_http_url_is_rejected(
    auth_client: FlaskClient, mock_fetch: MagicMock, route: str
) -> None:
    """A non-http(s) URL is neither fetched nor saved."""
    response = auth_client.post(route, data={"url": "javascript:alert(1)"})

    assert response.status_code == 302
    mock_fetch.assert_not_called()
    assert Guide.query.count() == 0
    with auth_client.session_transaction() as sess:
        assert (
            "error",
            "Please provide a valid http or https URL.",
        ) in sess["_flashes"]


@pytest.mark.parametrize("route", [GAME_URL, ACHIEVEMENT_URL])
def test_valid_submission_saves_metadata(
    auth_client: FlaskClient, mock_fetch: MagicMock, route: str
) -> None:
    """A logged-in user's http(s) guide is saved with its metadata."""
    response = auth_client.post(route, data={"url": "https://example.com/a"})

    assert response.status_code == 302
    guide = Guide.query.one()
    assert guide.url == "https://example.com/a"
    assert guide.title == "A title"
    assert guide.description == "A description"
