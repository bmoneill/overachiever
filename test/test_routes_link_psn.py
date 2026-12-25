"""Tests for :mod:`src.routes.link_psn`.

The real PSNAWP library runs against a fake server.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Generator
from typing import Any

import pytest
from flask.testing import FlaskClient
from psn_fakes import ACCOUNT_ID, FakePSN, connected_psn

from src.models.user import User


class FakePlayer:
    """The only player known to the fake server."""

    def __init__(self) -> None:
        self.about_me: str | None = ""
        self.status = 200
        self.server = FakePSN(self.answer)

    def answer(
        self, path: str, _query: dict[str, list[str]]
    ) -> tuple[int, Any]:
        """Answer a lookup by online ID, or by account ID."""
        if path.endswith("/profile2"):
            if "/CoolPlayer/" not in path:
                return 404, {}
            profile = {"accountId": ACCOUNT_ID, "onlineId": "CoolPlayer"}
            return 200, {"profile": profile}
        assert path.endswith(f"/{ACCOUNT_ID}/profiles")
        return self.status, {
            "onlineId": "CoolPlayer",
            "aboutMe": self.about_me,
            "avatars": [],
        }


@pytest.fixture()
def player(db_session) -> Generator[FakePlayer]:
    """Connect the application to a server that knows one player."""
    fake = FakePlayer()
    with connected_psn(fake.server):
        yield fake


def _post(client: FlaskClient, action: str, **data: str) -> str:
    """Submit a form of the settings page and return the resulting page."""
    page = client.get("/settings").text
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', page)
    assert match
    return client.post(
        f"/settings/psn/{action}",
        data={"csrf_token": match.group(1), **data},
        follow_redirects=True,
    ).text


def _start(client: FlaskClient) -> str:
    """Start linking and return the code shown on the settings page."""
    page = _post(client, "link", online_id=" CoolPlayer ")
    match = re.search(r"OA-[0-9A-F]{8}", page)
    assert match
    return match.group()


class TestPsnLink:
    """Tests for linking a PlayStation account."""

    @pytest.mark.parametrize("about_me", ["", None, "OA-00000000"])
    def test_online_id_alone_is_not_enough(
        self,
        auth_client: FlaskClient,
        auth_user: User,
        player: FakePlayer,
        about_me: str | None,
    ) -> None:
        """Regression test: knowing the online ID was all that it took."""
        player.about_me = about_me
        _start(auth_client)
        assert auth_user.psn_id is None

        assert "does not contain the code" in _post(auth_client, "verify")
        assert auth_user.psn_id is None

    def test_code_in_profile_links_account(
        self, auth_client: FlaskClient, auth_user: User, player: FakePlayer
    ) -> None:
        """The code may be anywhere in the text, in any case."""
        player.about_me = f"Hi! {_start(auth_client).lower()} :)"

        page = _post(auth_client, "verify")

        assert "linked successfully" in page
        assert auth_user.psn_id == ACCOUNT_ID
        assert "OA-" not in page

    def test_code_added_after_a_first_try_is_found(
        self, auth_client: FlaskClient, auth_user: User, player: FakePlayer
    ) -> None:
        """The cached profile does not contain the code yet."""
        code = _start(auth_client)
        assert "does not contain the code" in _post(auth_client, "verify")

        player.about_me = code
        _post(auth_client, "verify")

        assert auth_user.psn_id == ACCOUNT_ID

    def test_owner_takes_account_back(
        self,
        auth_client: FlaskClient,
        auth_user: User,
        make_user,
        db_session,
        player: FakePlayer,
    ) -> None:
        """Regression test: a false claim kept the real owner out."""
        other = make_user(psn_id=ACCOUNT_ID)
        db_session.commit()

        player.about_me = _start(auth_client)
        _post(auth_client, "verify")

        db_session.refresh(other)
        assert auth_user.psn_id == ACCOUNT_ID
        assert other.psn_id is None

    def test_code_of_another_user_does_not_work(
        self,
        auth_client: FlaskClient,
        auth_user: User,
        make_user,
        db_session,
        switch_user: Callable[[FlaskClient, User], None],
        player: FakePlayer,
    ) -> None:
        """A pending link belongs to the user who started it."""
        player.about_me = _start(auth_client)
        other = make_user()
        db_session.commit()
        switch_user(auth_client, other)

        page = _post(auth_client, "verify")

        assert "start linking your PSN account again" in page
        assert other.psn_id is None

    def test_private_profile_is_explained(
        self, auth_client: FlaskClient, auth_user: User, player: FakePlayer
    ) -> None:
        """Users learn what to change if we may not see the profile."""
        _start(auth_client)
        player.status = 403

        page = _post(auth_client, "verify")

        assert "Allow anyone to see your profile" in page
        assert auth_user.psn_id is None

    def test_unknown_online_id(
        self, auth_client: FlaskClient, player: FakePlayer
    ) -> None:
        """Lookup errors are shown, and no code is given."""
        page = _post(auth_client, "link", online_id="Nobody")

        assert "Not found on PSN." in page
        assert "OA-" not in page

    def test_empty_online_id(
        self, auth_client: FlaskClient, player: FakePlayer
    ) -> None:
        """An online ID is required."""
        assert "Please enter" in _post(auth_client, "link", online_id=" ")
        assert player.server.calls == []

    def test_already_linked(
        self,
        auth_client: FlaskClient,
        auth_user: User,
        db_session,
        player: FakePlayer,
    ) -> None:
        """A second account cannot be linked without unlinking the first."""
        auth_user.psn_id = "1"
        db_session.commit()
        player.server.handler = lambda path, query: (500, {})

        page = _post(auth_client, "link", online_id="CoolPlayer")

        assert "already linked" in page
        assert auth_user.psn_id == "1"

    @pytest.mark.parametrize("action", ["link", "verify"])
    @pytest.mark.parametrize("token", [None, "forged"])
    def test_token_is_required(
        self,
        auth_client: FlaskClient,
        auth_user: User,
        player: FakePlayer,
        action: str,
        token: str | None,
    ) -> None:
        """Neither form works without a valid CSRF token."""
        player.about_me = _start(auth_client)
        sent = len(player.server.calls)
        data = {"online_id": "Someone"} | (
            {"csrf_token": token} if token else {}
        )

        response = auth_client.post(
            f"/settings/psn/{action}", data=data, follow_redirects=True
        )

        assert "form has expired" in response.text
        assert len(player.server.calls) == sent
        assert auth_user.psn_id is None

    @pytest.mark.parametrize("action", ["link", "verify"])
    def test_login_is_required(self, client: FlaskClient, action: str) -> None:
        """Both routes are for logged-in users only."""
        response = client.post(f"/settings/psn/{action}")

        assert response.status_code == 302
        assert "/login" in response.headers["Location"]
