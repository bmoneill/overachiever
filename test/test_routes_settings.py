"""Tests for :mod:`src.routes.settings`.

Covers the settings page (``GET /settings``), Xbox linking / unlinking
(``POST /settings/xbox/link``, ``POST /settings/xbox/unlink``), and
Steam linking / unlinking (``POST /settings/steam/link``,
``POST /settings/steam/unlink``).
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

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


class TestXboxLink:
    """Tests for the ``POST /settings/xbox/link`` endpoint."""

    def test_xbox_link_empty_gamertag(self, auth_client: FlaskClient) -> None:
        """Submitting an empty gamertag should redirect back to /settings."""
        response = auth_client.post(
            "/settings/xbox/link",
            data={"gamertag": ""},
        )

        assert response.status_code == 302
        assert "/settings" in response.headers["Location"]

    def test_xbox_link_already_linked(
        self, auth_client: FlaskClient, auth_user: User, db_session
    ) -> None:
        """If the user already has an XUID, linking should be rejected."""
        auth_user.xuid = "1111111111"
        db_session.commit()

        response = auth_client.post(
            "/settings/xbox/link",
            data={"gamertag": "blablabla"},
        )

        assert response.status_code == 302
        assert "/settings" in response.headers["Location"]

        db_session.refresh(auth_user)
        assert auth_user.xuid == "1111111111"

    @patch("src.routes.settings.XboxProfileAPI.get_xuid_from_gamertag")
    def test_xbox_link_gamertag_not_found(
        self,
        mock_get_xuid: MagicMock,
        auth_client: FlaskClient,
        auth_user: User,
        db_session,
    ) -> None:
        """If the API returns no XUID the user should be redirected back."""
        mock_get_xuid.return_value = None

        response = auth_client.post(
            "/settings/xbox/link",
            data={"gamertag": "NonExistentTag"},
        )

        assert response.status_code == 302
        assert "/settings" in response.headers["Location"]

        mock_get_xuid.assert_called_once_with("NonExistentTag")
        db_session.refresh(auth_user)
        assert auth_user.xuid is None

    @patch("src.routes.settings.XboxProfileAPI.get_xuid_from_gamertag")
    def test_xbox_link_taken_by_other_user(
        self,
        mock_get_xuid: MagicMock,
        auth_client: FlaskClient,
        auth_user: User,
        make_user,
        db_session,
    ) -> None:
        """Linking an XUID that belongs to another user should be rejected."""
        mock_get_xuid.return_value = "9999999999"

        other = make_user(
            username="otheruser",
            email="other@example.com",
            password_hash="hash",
            xuid="9999999999",
        )
        db_session.commit()

        response = auth_client.post(
            "/settings/xbox/link",
            data={"gamertag": "OtherGamer"},
        )

        assert response.status_code == 302
        assert "/settings" in response.headers["Location"]

        mock_get_xuid.assert_called_once_with("OtherGamer")
        db_session.refresh(auth_user)
        assert auth_user.xuid is None

    @patch("src.routes.settings.XboxProfileAPI.get_xuid_from_gamertag")
    def test_xbox_link_success(
        self,
        mock_get_xuid: MagicMock,
        auth_client: FlaskClient,
        auth_user: User,
        db_session,
    ) -> None:
        """A valid, unclaimed XUID should be linked to the user."""
        mock_get_xuid.return_value = "1234567890"

        response = auth_client.post(
            "/settings/xbox/link",
            data={"gamertag": "CoolGamer"},
        )

        assert response.status_code == 302
        assert "/settings" in response.headers["Location"]

        mock_get_xuid.assert_called_once_with("CoolGamer")
        db_session.refresh(auth_user)
        assert auth_user.xuid == "1234567890"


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


class TestSteamLinkRemoved:
    """The manual Steam link form was replaced by Steam OpenID."""

    def test_manual_steam_link_route_gone(
        self, auth_client: FlaskClient
    ) -> None:
        """POST /settings/steam/link no longer exists."""
        response = auth_client.post(
            "/settings/steam/link", data={"steam_input": "123"}
        )

        assert response.status_code == 404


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
