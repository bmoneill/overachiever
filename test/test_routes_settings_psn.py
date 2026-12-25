"""Tests for :mod:`src.routes.settings_psn` and pages that show PSN data."""

from __future__ import annotations

import re
from collections.abc import Generator
from unittest.mock import MagicMock, patch

import pytest
from flask.testing import FlaskClient

from src import app as src_app
from src.api.profile import Profile, ProfileAPIError
from src.helpers.platform import PLATFORM_PSN
from src.models.user import User

ACCOUNT_ID = "1234567890123456789"


@pytest.fixture()
def resolve() -> Generator[MagicMock]:
    """Mock the online ID lookup."""
    with patch(
        "src.routes.settings_psn.PSNProfileAPI.resolve_online_id",
        return_value=ACCOUNT_ID,
    ) as mock:
        yield mock


def _token(client: FlaskClient) -> str:
    """Return the CSRF token from the settings page."""
    page = client.get("/settings").get_data(as_text=True)
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', page)
    assert match is not None
    return match.group(1)


def _link(client: FlaskClient, online_id: str = "Ben") -> str:
    """Submit the link form and return the resulting page."""
    return client.post(
        "/settings/psn/link",
        data={"online_id": online_id, "csrf_token": _token(client)},
        follow_redirects=True,
    ).get_data(as_text=True)


@pytest.mark.parametrize("action", ["link", "unlink"])
def test_login_required(client: FlaskClient, action: str) -> None:
    """Both routes should redirect anonymous visitors to the login page."""
    response = client.post(f"/settings/psn/{action}")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_link(auth_client, auth_user: User, resolve: MagicMock) -> None:
    """Linking should store the permanent account ID."""
    assert "linked successfully" in _link(auth_client, " Ben ")
    resolve.assert_called_once_with("Ben")
    assert auth_user.psn_id == ACCOUNT_ID


def test_link_empty(auth_client, auth_user, resolve: MagicMock) -> None:
    """An empty online ID should be rejected."""
    assert "Please enter" in _link(auth_client, "  ")
    resolve.assert_not_called()


def test_link_twice(auth_client, auth_user, db_session, resolve) -> None:
    """A second link should be rejected without a lookup."""
    auth_user.psn_id = "1"
    db_session.commit()
    assert "already linked" in _link(auth_client)
    resolve.assert_not_called()


def test_link_lookup_failure(auth_client, auth_user, resolve) -> None:
    """Lookup errors should be shown."""
    resolve.side_effect = ProfileAPIError("Not found on PSN.")
    assert "Not found on PSN." in _link(auth_client)
    assert auth_user.psn_id is None


def test_link_taken(
    auth_client, auth_user, make_user, db_session, resolve
) -> None:
    """An account linked to someone else should be rejected."""
    make_user(psn_id=ACCOUNT_ID)
    db_session.commit()
    assert "another user" in _link(auth_client)
    assert auth_user.psn_id is None


def test_link_race(auth_client, auth_user, db_session, resolve) -> None:
    """A link made by someone else after the check should be rejected."""
    db_session.add(
        User(
            username="other",
            email="other@example.com",
            password_hash="x",
            psn_id=ACCOUNT_ID,
        )
    )
    db_session.commit()
    # Make the check miss the other user, as it would during a race.
    with patch("src.routes.settings_psn.User") as user_model:
        user_model.query.filter.return_value.first.return_value = None
        page = _link(auth_client)

    assert "another user" in page
    assert db_session.get(User, auth_user.id).psn_id is None


def test_unlink(auth_client, auth_user, db_session) -> None:
    """Unlinking should clear the account ID."""
    auth_user.psn_id = ACCOUNT_ID
    db_session.commit()
    auth_client.post(
        "/settings/psn/unlink", data={"csrf_token": _token(auth_client)}
    )
    assert auth_user.psn_id is None


@pytest.mark.parametrize(
    ("module", "path"),
    [("settings", "/settings"), ("profile", "/profile/testuser")],
)
def test_pages_show_psn_name(
    auth_client, auth_user, db_session, module: str, path: str
) -> None:
    """Pages should show the PSN name, and still load if PSN fails."""
    auth_user.psn_id = ACCOUNT_ID
    auth_user.display_gamertags = True
    db_session.commit()
    with patch(f"src.routes.{module}.PSNProfileAPI") as api:
        get_profile = api.return_value.get_user_profile
        get_profile.return_value = Profile(PLATFORM_PSN, "TrophyBen")
        assert "TrophyBen" in auth_client.get(path).get_data(as_text=True)
        get_profile.side_effect = ProfileAPIError("down")
        assert auth_client.get(path).status_code == 200


@pytest.mark.parametrize("token", [None, "forged"])
def test_forged_link_is_rejected(
    auth_client, auth_user, resolve: MagicMock, token: str | None
) -> None:
    """Linking without a valid CSRF token should do nothing."""
    data = {"online_id": "Attacker"}
    if token:
        data["csrf_token"] = token
    response = auth_client.post(
        "/settings/psn/link", data=data, follow_redirects=True
    )
    assert "form has expired" in response.get_data(as_text=True)
    resolve.assert_not_called()
    assert auth_user.psn_id is None


def test_forged_unlink_is_rejected(auth_client, auth_user, db_session) -> None:
    """Unlinking without a CSRF token should keep the account."""
    auth_user.psn_id = ACCOUNT_ID
    db_session.commit()
    auth_client.post("/settings/psn/unlink")
    assert auth_user.psn_id == ACCOUNT_ID


def test_login_cookies_are_same_site() -> None:
    """Other sites' form posts should not carry the login cookies."""
    assert src_app.config["SESSION_COOKIE_SAMESITE"] == "Lax"
    assert src_app.config["REMEMBER_COOKIE_SAMESITE"] == "Lax"
