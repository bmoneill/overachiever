"""Tests for :mod:`src.routes.settings_psn` and pages that show PSN data."""

from __future__ import annotations

import re
from unittest.mock import patch

import pytest
from flask.testing import FlaskClient

from src import app as src_app
from src.api.profile import Profile, ProfileAPIError
from src.helpers.platform import PLATFORM_PSN

ACCOUNT_ID = "1234567890123456789"


def _token(client: FlaskClient) -> str:
    """Return the CSRF token from the settings page."""
    page = client.get("/settings").get_data(as_text=True)
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', page)
    assert match is not None
    return match.group(1)


def test_login_required(client: FlaskClient) -> None:
    """The route should redirect anonymous visitors to the login page."""
    response = client.post("/settings/psn/unlink")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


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
