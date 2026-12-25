"""Tests for the security-relevant behaviour of :mod:`src.routes.games`."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import requests
from flask.testing import FlaskClient

from src.models.guide import Guide

GUIDE_PATHS = [
    "/games/anyone/steam/440/guides",
    "/games/anyone/steam/440/achievement/1/guides",
]


@pytest.mark.parametrize("path", GUIDE_PATHS)
class TestGuideSubmission:
    """Tests for submitting a guide URL."""

    @patch("src.routes.games.fetch_public_text")
    def test_anonymous_submission_fetches_nothing(
        self, mock_fetch: MagicMock, client: FlaskClient, path: str
    ) -> None:
        """Without a login the URL must not be fetched or stored."""
        response = client.post(path, data={"url": "http://example.com/"})

        assert response.status_code == 302
        assert "/login" in response.headers["Location"]
        mock_fetch.assert_not_called()
        assert Guide.query.count() == 0

    @patch("src.routes.games.fetch_public_text")
    def test_logged_in_submission_stores_metadata(
        self, mock_fetch: MagicMock, auth_client: FlaskClient, path: str
    ) -> None:
        """A logged-in user can still submit a guide."""
        mock_fetch.return_value = "<title>My guide</title>"

        response = auth_client.post(path, data={"url": "http://example.com/"})

        assert response.status_code == 302
        mock_fetch.assert_called_once_with("http://example.com/")
        assert Guide.query.one().title == "My guide"

    def test_internal_page_is_not_disclosed(
        self, auth_client: FlaskClient, path: str
    ) -> None:
        """An internal URL is never contacted, so it yields no metadata."""
        with patch("socket.create_connection") as connect:
            auth_client.post(path, data={"url": "http://127.0.0.1/admin"})

        connect.assert_not_called()
        assert Guide.query.one().title is None


class TestApiKeyIsNotDisclosed:
    """Failures of the platform APIs must not reveal the API keys."""

    def test_games_page_when_steam_is_unreachable(
        self,
        client: FlaskClient,
        make_user,
        db_session,
        mock_steam_api_key: None,
    ) -> None:
        """The error shown to visitors must not contain the Steam key."""
        make_user(username="gamer", email="gamer@example.com", steam_id="7")
        db_session.commit()
        error = requests.ConnectionError(
            "Max retries exceeded with url: /x?key=fake-steam-key&steamid=7"
        )

        with patch("requests.request", side_effect=error):
            response = client.get("/games/gamer")

        assert response.status_code == 200
        assert "Failed to reach Steam API." in response.text
        assert "fake-steam-key" not in response.text
