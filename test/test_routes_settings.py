"""Tests for :mod:`src.routes.settings`.

Covers the settings page (``GET /settings``) and unlinking of accounts
(``POST /settings/xbox/unlink``, ``POST /settings/steam/unlink``).
"""

from __future__ import annotations

from flask.testing import FlaskClient

from src.models.user import User


class TestSettingsPage:
    """Tests for the ``GET /settings`` endpoint."""

    def test_settings_unauthenticated_redirects(
        self, client: FlaskClient
    ) -> None:
        """An unauthenticated GET /settings should redirect (302) to /login."""
        response = client.get("/settings")

        assert response.status_code == 302
        assert "/login" in response.headers["Location"]

    def test_settings_authenticated_returns_200(
        self, auth_client: FlaskClient
    ) -> None:
        """An authenticated GET /settings should return 200."""
        response = auth_client.get("/settings")

        assert response.status_code == 200


class TestXboxUnlink:
    """Tests for the ``POST /settings/xbox/unlink`` endpoint."""

    def test_xbox_unlink_success(
        self, auth_client: FlaskClient, auth_user: User, db_session
    ) -> None:
        """Unlinking should clear the user's XUID and redirect."""
        auth_user.xuid = "1234567890"
        db_session.commit()

        response = auth_client.post("/settings/xbox/unlink")

        assert response.status_code == 302
        assert "/settings" in response.headers["Location"]

        db_session.refresh(auth_user)
        assert auth_user.xuid is None


class TestSteamUnlink:
    """Tests for the ``POST /settings/steam/unlink`` endpoint."""

    def test_steam_unlink_success(
        self, auth_client: FlaskClient, auth_user: User, db_session
    ) -> None:
        """Unlinking should clear the user's Steam ID and redirect."""
        auth_user.steam_id = "76561198000000001"
        db_session.commit()

        response = auth_client.post("/settings/steam/unlink")

        assert response.status_code == 302
        assert "/settings" in response.headers["Location"]

        db_session.refresh(auth_user)
        assert auth_user.steam_id is None
