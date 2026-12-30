"""Tests for :mod:`src.routes.link_steam`."""

from __future__ import annotations

from typing import Callable, Iterator
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit

import pytest
from flask.testing import FlaskClient

from src.api.achievement_api import AchievementAPIError
from src.api.steam_openid import STEAM_OPENID_URL, SteamOpenIDError
from src.helpers.platform import PLATFORM_STEAM
from src.helpers.platform_profiles import get_profile
from src.models.user import User

STEAM_ID = "76561198000000001"


@pytest.fixture(autouse=True)
def steam() -> Iterator[MagicMock]:
    """Replace the Steam Web API."""
    players = {"players": [{"personaname": "Gabe"}]}
    with patch("src.api.steam.steam_get", return_value=players) as mock:
        yield mock


def _start(client: FlaskClient) -> str:
    """Start linking and return the path Steam would send the user back to."""
    response = client.post("/settings/steam/link")
    assert response.status_code == 302
    location = response.headers["Location"]
    assert location.startswith(f"{STEAM_OPENID_URL}?")
    return_to = parse_qs(urlsplit(location).query)["openid.return_to"][0]
    url = urlsplit(return_to)
    return f"{url.path}?{url.query}"


class TestSteamLink:
    """Tests for linking a Steam account."""

    def test_id_from_the_form_is_not_trusted(
        self, auth_client: FlaskClient, auth_user: User, db_session
    ) -> None:
        """Regression test: any Steam ID could be claimed by entering it."""
        response = auth_client.post(
            "/settings/steam/link",
            data={"steam_input_type": "steam_id", "steam_input": STEAM_ID},
        )

        assert response.headers["Location"].startswith(STEAM_OPENID_URL)
        db_session.refresh(auth_user)
        assert auth_user.steam_id is None

    @pytest.mark.parametrize(
        ("configured", "expected"),
        [
            ("", "http://localhost:8001"),
            ("https://a.example/", "https://a.example"),
        ],
    )
    def test_steam_returns_to_the_public_address(
        self,
        auth_client: FlaskClient,
        monkeypatch: pytest.MonkeyPatch,
        configured: str,
        expected: str,
    ) -> None:
        """Regression test: behind a proxy, the address began with http."""
        monkeypatch.setenv("PUBLIC_BASE_URL", configured)

        location = auth_client.post("/settings/steam/link").headers["Location"]

        query = parse_qs(urlsplit(location).query)
        assert query["openid.realm"] == [f"{expected}/"]
        assert query["openid.return_to"][0].startswith(
            f"{expected}/settings/steam/callback?state="
        )

    @patch("src.routes.link_steam.verify_login", return_value=STEAM_ID)
    def test_verified_account_is_linked(
        self,
        mock_verify: MagicMock,
        auth_client: FlaskClient,
        auth_user: User,
        db_session,
    ) -> None:
        """The account the user signed in to gets linked."""
        path = _start(auth_client)
        response = auth_client.get(path)

        assert "/settings" in response.headers["Location"]
        assert mock_verify.call_args.args[1].endswith(path)
        db_session.refresh(auth_user)
        assert auth_user.steam_id == STEAM_ID
        assert get_profile(auth_user, PLATFORM_STEAM).name == "Gabe"

    @patch("src.routes.link_steam.verify_login", return_value=STEAM_ID)
    def test_account_is_shown_if_the_lookup_fails(
        self,
        _mock_verify: MagicMock,
        auth_client: FlaskClient,
        auth_user: User,
        db_session,
        steam: MagicMock,
    ) -> None:
        """Regression test: nothing was stored, so it was left off."""
        steam.side_effect = AchievementAPIError("down")

        auth_client.get(_start(auth_client))

        assert get_profile(auth_user, PLATFORM_STEAM).name == "Steam account"

    @patch("src.routes.link_steam.verify_login", return_value=STEAM_ID)
    def test_owner_takes_account_back(
        self,
        _mock_verify: MagicMock,
        auth_client: FlaskClient,
        auth_user: User,
        make_user,
        db_session,
    ) -> None:
        """Regression test: a false claim kept the real owner out."""
        impostor = make_user(
            username="impostor", email="i@example.com", steam_id=STEAM_ID
        )
        db_session.commit()

        auth_client.get(_start(auth_client))

        db_session.refresh(auth_user)
        db_session.refresh(impostor)
        assert auth_user.steam_id == STEAM_ID
        assert impostor.steam_id is None

    @patch(
        "src.routes.link_steam.verify_login",
        side_effect=SteamOpenIDError("Nope."),
    )
    def test_failed_verification_links_nothing(
        self,
        _mock_verify: MagicMock,
        auth_client: FlaskClient,
        auth_user: User,
        db_session,
    ) -> None:
        """The reason is shown and the account stays unlinked."""
        response = auth_client.get(_start(auth_client), follow_redirects=True)

        assert "Nope." in response.text
        db_session.refresh(auth_user)
        assert auth_user.steam_id is None

    @patch("src.routes.link_steam.verify_login", return_value=STEAM_ID)
    def test_callback_needs_a_link_started_by_the_user(
        self,
        mock_verify: MagicMock,
        auth_client: FlaskClient,
        auth_user: User,
        make_user,
        db_session,
        switch_user: Callable[[FlaskClient, User], None],
    ) -> None:
        """Answers cannot be passed to someone else, or used twice."""
        auth_client.get("/settings/steam/callback?state=x")
        mock_verify.assert_not_called()

        path = _start(auth_client)
        other = make_user(username="other", email="o@example.com")
        db_session.commit()
        switch_user(auth_client, other)
        auth_client.get(path)
        auth_client.get(path)

        mock_verify.assert_not_called()
        db_session.refresh(other)
        assert other.steam_id is None

    def test_already_linked(
        self, auth_client: FlaskClient, auth_user: User, db_session
    ) -> None:
        """A second account cannot be linked without unlinking the first."""
        auth_user.steam_id = "1"
        db_session.commit()

        response = auth_client.post("/settings/steam/link")

        assert "/settings" in response.headers["Location"]

    def test_login_is_required(self, client: FlaskClient) -> None:
        """Both routes are for logged-in users only."""
        for response in (
            client.post("/settings/steam/link"),
            client.get("/settings/steam/callback"),
        ):
            assert response.status_code == 302
            assert "/login" in response.headers["Location"]
