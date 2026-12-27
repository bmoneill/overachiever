"""Tests for :mod:`src.routes.link_xbox`."""

from __future__ import annotations

import re
from typing import Callable
from unittest.mock import MagicMock, patch

import pytest
from flask.testing import FlaskClient

from src.helpers.platform import PLATFORM_XBOX
from src.helpers.platform_profiles import get_profile
from src.models.user import User

XUID = "2535428000000000"


class FakeXbox:
    """A stand-in for OpenXBL that knows a single player."""

    def __init__(self) -> None:
        self.bio = ""
        self.owner = XUID

    def get(self, path: str, fresh: bool = False) -> dict:
        """Answer the requests made by the link and settings pages."""
        if path == f"/v2/account/{XUID}":
            settings = [{"id": "Gamertag", "value": "CoolGamer"}]
            return {"profileUsers": [{"id": XUID, "settings": settings}]}
        if path.startswith("/v2/search/"):
            found = path == "/v2/search/CoolGamer"
            person = {"gamertag": "CoolGamer", "xuid": XUID}
            return {"people": [person] if found else []}
        assert path == "/v2/friends/search?gt=CoolGamer"
        assert fresh, "A cached bio would not contain the code yet."
        settings = [{"id": "Bio", "value": self.bio}]
        return {"profileUsers": [{"id": self.owner, "settings": settings}]}


@pytest.fixture()
def xbox():
    """Replace OpenXBL with :class:`FakeXbox`."""
    fake = FakeXbox()
    with patch("src.api.xbox.xbl_get", fake.get):
        yield fake


def _start(client: FlaskClient) -> str:
    """Start linking and return the code shown on the settings page."""
    response = client.post(
        "/settings/xbox/link",
        data={"gamertag": "CoolGamer"},
        follow_redirects=True,
    )
    match = re.search(r"OA-[0-9A-F]{8}", response.text)
    assert match
    return match.group()


class TestXboxLink:
    """Tests for linking an Xbox account."""

    def test_gamertag_alone_is_not_enough(
        self,
        auth_client: FlaskClient,
        auth_user: User,
        db_session,
        xbox: FakeXbox,
    ) -> None:
        """Regression test: any account could be claimed by its gamertag."""
        _start(auth_client)
        response = auth_client.post(
            "/settings/xbox/verify", follow_redirects=True
        )

        assert "does not contain the code" in response.text
        db_session.refresh(auth_user)
        assert auth_user.xuid is None

    def test_code_in_bio_links_account(
        self,
        auth_client: FlaskClient,
        auth_user: User,
        db_session,
        xbox: FakeXbox,
    ) -> None:
        """The code may be anywhere in the bio, in any case."""
        xbox.bio = f"Hi! {_start(auth_client).lower()} :)"
        response = auth_client.post(
            "/settings/xbox/verify", follow_redirects=True
        )

        assert "linked successfully" in response.text
        db_session.refresh(auth_user)
        assert auth_user.xuid == XUID
        assert get_profile(auth_user, PLATFORM_XBOX).name == "CoolGamer"

    def test_owner_takes_account_back(
        self,
        auth_client: FlaskClient,
        auth_user: User,
        make_user,
        db_session,
        xbox: FakeXbox,
    ) -> None:
        """Regression test: a false claim kept the real owner out."""
        impostor = make_user(
            username="impostor", email="i@example.com", xuid=XUID
        )
        db_session.commit()

        xbox.bio = _start(auth_client)
        auth_client.post("/settings/xbox/verify")

        db_session.refresh(auth_user)
        db_session.refresh(impostor)
        assert auth_user.xuid == XUID
        assert impostor.xuid is None

    def test_code_of_another_user_does_not_work(
        self,
        auth_client: FlaskClient,
        auth_user: User,
        make_user,
        db_session,
        switch_user: Callable[[FlaskClient, User], None],
        xbox: FakeXbox,
    ) -> None:
        """A pending link belongs to the user who started it."""
        xbox.bio = _start(auth_client)
        other = make_user(username="other", email="o@example.com")
        db_session.commit()
        switch_user(auth_client, other)

        auth_client.post("/settings/xbox/verify")

        db_session.refresh(other)
        assert other.xuid is None

    def test_gamertag_that_changed_hands_is_rejected(
        self,
        auth_client: FlaskClient,
        auth_user: User,
        db_session,
        xbox: FakeXbox,
    ) -> None:
        """The bio must belong to the account that is being linked."""
        xbox.bio = _start(auth_client)
        xbox.owner = "1"
        auth_client.post("/settings/xbox/verify")

        db_session.refresh(auth_user)
        assert auth_user.xuid is None

    def test_unknown_gamertag_is_reported(
        self, auth_client: FlaskClient, xbox: FakeXbox
    ) -> None:
        """Regression test: a search without results caused a 500."""
        response = auth_client.post(
            "/settings/xbox/link",
            data={"gamertag": "Nobody"},
            follow_redirects=True,
        )

        assert response.status_code == 200
        assert "No player named Nobody was found." in response.text

    def test_verify_without_pending_link(
        self, auth_client: FlaskClient
    ) -> None:
        """Verifying requires a link that was started before."""
        response = auth_client.post(
            "/settings/xbox/verify", follow_redirects=True
        )
        assert "start linking your Xbox account again" in response.text

    def test_empty_gamertag(self, auth_client: FlaskClient) -> None:
        """A gamertag is required."""
        response = auth_client.post(
            "/settings/xbox/link", data={"gamertag": " "}, follow_redirects=True
        )
        assert "enter a valid gamertag" in response.text

    def test_already_linked(
        self, auth_client: FlaskClient, auth_user: User, db_session
    ) -> None:
        """A second account cannot be linked without unlinking the first."""
        auth_user.xuid = "1"
        db_session.commit()

        response = auth_client.post(
            "/settings/xbox/link", data={"gamertag": "CoolGamer"}
        )

        assert "/settings" in response.headers["Location"]
        db_session.refresh(auth_user)
        assert auth_user.xuid == "1"

    @patch("src.api.xbox.make_request")
    def test_path_traversal_is_rejected(
        self,
        mock_request: MagicMock,
        auth_client: FlaskClient,
        mock_openxbl_api_key: None,
    ) -> None:
        """A gamertag cannot be used to reach another OpenXBL endpoint."""
        response = auth_client.post(
            "/settings/xbox/link", data={"gamertag": "../clubs/delete/1?x="}
        )

        assert "/settings" in response.headers["Location"]
        mock_request.assert_not_called()

    def test_login_is_required(self, client: FlaskClient) -> None:
        """Both routes are for logged-in users only."""
        for path in ("/settings/xbox/link", "/settings/xbox/verify"):
            response = client.post(path)
            assert response.status_code == 302
            assert "/login" in response.headers["Location"]
