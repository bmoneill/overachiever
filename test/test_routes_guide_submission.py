"""Tests for guide submission on all pages that have a form for it."""

from __future__ import annotations

from typing import Callable, Generator
from unittest.mock import MagicMock, patch

import pytest
from flask.testing import FlaskClient

from src.models.guide import Guide

GAME_URL = "/games/testuser/xbox/500/guides"
ACHIEVEMENT_URL = "/games/testuser/xbox/500/achievement/1/guides"
PUBLIC_GAME_URL = "/guides/xbox/500"
PUBLIC_ACHIEVEMENT_URL = "/guides/xbox/500/achievement/1"
ROUTES = [GAME_URL, ACHIEVEMENT_URL, PUBLIC_GAME_URL, PUBLIC_ACHIEVEMENT_URL]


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
        "src.helpers.guide_submission.fetch_url_metadata",
        return_value=("A title", "A description"),
    ) as mock:
        yield mock


@pytest.mark.parametrize("route", ROUTES)
def test_anonymous_submission_redirects_to_login(
    client: FlaskClient, mock_fetch: MagicMock, route: str
) -> None:
    """Anonymous users are sent to log in and nothing is fetched or saved."""
    response = client.post(route, data={"url": "https://example.com/a"})

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]
    mock_fetch.assert_not_called()
    assert Guide.query.count() == 0


@pytest.mark.parametrize("route", ROUTES)
def test_non_http_url_is_rejected(
    auth_client: FlaskClient, mock_fetch: MagicMock, route: str
) -> None:
    """A non-http(s) URL is neither fetched nor saved."""
    response = auth_client.post(route, data={"url": "javascript:alert(1)"})

    assert "Please provide a valid http or https URL." in response.text
    mock_fetch.assert_not_called()
    assert Guide.query.count() == 0


@pytest.mark.parametrize("route", ROUTES)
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
    assert response.headers["Location"] == route


@pytest.mark.parametrize("route", ROUTES)
def test_form_is_only_shown_to_users(
    client: FlaskClient, auth_user, switch_user: Callable, route: str
) -> None:
    """Regression test: the public page of a game had no form at all."""
    assert f'action="{route}"' not in client.get(route).text
    switch_user(client, auth_user)
    assert f'action="{route}"' in client.get(route).text


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize(
    ("url", "note", "message"),
    [
        (f"https://example.com/{'a' * 2000}", "", "The URL can&#39;t be"),
        ("https://example.com/a", "n" * 101, "Your note can&#39;t be"),
    ],
)
def test_refused_input_is_kept(
    auth_client: FlaskClient,
    mock_fetch: MagicMock,
    route: str,
    url: str,
    note: str,
    message: str,
) -> None:
    """Regression test: notes and links of any length were stored."""
    response = auth_client.post(route, data={"url": url, "note": note})

    assert message in response.text
    assert f'value="{url}"' in response.text
    assert f'value="{note}"' in response.text
    mock_fetch.assert_not_called()
    assert Guide.query.count() == 0


@pytest.mark.parametrize("route", ROUTES)
def test_duplicate_is_refused(
    auth_client: FlaskClient, mock_fetch: MagicMock, route: str
) -> None:
    """Regression test: the same guide could be added to a game repeatedly."""
    for _ in range(3):
        response = auth_client.post(route, data={"url": "https://a.example/"})

    assert "has already been submitted" in response.text
    assert Guide.query.count() == 1
    mock_fetch.assert_called_once()


def test_unknown_game_is_refused(
    auth_client: FlaskClient, mock_fetch: MagicMock
) -> None:
    """The public page also exists for games that are not in the database."""
    assert "Submit a guide" not in auth_client.get("/guides/xbox/9").text

    auth_client.post("/guides/xbox/9", data={"url": "https://a.example/"})

    mock_fetch.assert_not_called()
    assert Guide.query.count() == 0


def test_long_values_from_before_the_limits(
    client: FlaskClient, make_guide
) -> None:
    """Only the start of them is shown."""
    make_guide(
        title_id="500",
        achievement_id=None,
        url=f"https://example.com/{'u' * 9000}",
        title="t" * 9000,
        description="d" * 9000,
        note="n" * 9000,
    )

    for page in (client.get(PUBLIC_GAME_URL).text, client.get("/").text):
        assert "t" * 150 in page
        assert "example.com/" + "u" * 2000 not in page
        assert not any(letter * 510 in page for letter in "tdn")
