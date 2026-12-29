"""Tests for choosing and showing the profile picture through the pages."""

from __future__ import annotations

from typing import Iterator
from unittest.mock import MagicMock, patch

import pytest
from flask.testing import FlaskClient

from src.api.profile import ProfileAPIError
from src.helpers.platform import PLATFORM_STEAM
from src.helpers.platform_profiles import save_profile

AVATAR = "https://images.example.com/avatar.png"


@pytest.fixture(autouse=True)
def steam_profile() -> Iterator[MagicMock]:
    """Replace Steam's profile lookup and the picture download."""
    with (
        patch(
            "src.api.steam.SteamProfileAPI.fetch_profile",
            return_value=("Ben", AVATAR),
        ) as fetch,
        patch("src.helpers.image_cache.refresh_image"),
    ):
        yield fetch


def _token(client: FlaskClient) -> str:
    """Return the CSRF token of the profile editing page."""
    html = client.get("/profile/testuser/edit").text
    return html.split('name="csrf_token" value="')[1].split('"')[0]


@pytest.fixture()
def linked(auth_client: FlaskClient, db_session) -> FlaskClient:
    """Log in a user with a linked Steam account."""
    auth_client._user.steam_id = "1"
    db_session.commit()
    return auth_client


class TestProfilePicture:
    """Tests for ``/profile-picture``."""

    def _choose(self, client: FlaskClient, platform: str, token: str):
        """Send the form."""
        return client.post(
            "/profile-picture",
            data={"platform": platform, "csrf_token": token},
            follow_redirects=True,
        )

    def test_choose_show_and_remove(self, linked, db_session) -> None:
        """The picture appears on the profile and in search, until removed."""
        linked._user.email_verified = True
        save_profile(linked._user, PLATFORM_STEAM)

        response = self._choose(linked, "steam", _token(linked))

        assert "Profile picture updated!" in response.text
        assert linked._user.avatar_platform == PLATFORM_STEAM
        for page in ("/profile/testuser", "/search?q=testuser"):
            assert "/static/img/" in linked.get(page).text

        self._choose(linked, "", _token(linked))

        assert linked._user.avatar_platform is None
        for page in ("/profile/testuser", "/search?q=testuser"):
            assert "/static/img/" not in linked.get(page).text

    @pytest.mark.parametrize("stored", [True, False])
    def test_account_without_picture_can_be_chosen(
        self, linked, steam_profile, stored: bool
    ) -> None:
        """Regression test: the page asked to link the account again."""
        if stored:
            steam_profile.side_effect = ProfileAPIError("down")
            save_profile(linked._user, PLATFORM_STEAM, "Steam account")
            steam_profile.side_effect = None
        page = linked.get("/profile/testuser/edit").text
        assert 'value="steam"' in page
        assert ("(Steam account)" in page) is stored
        assert "()" not in page
        assert "Link an account" not in page

        response = self._choose(linked, "steam", _token(linked))

        assert "Profile picture updated!" in response.text
        assert linked._user.avatar_platform == PLATFORM_STEAM

    def test_page_without_linked_account(self, auth_client) -> None:
        """There is nothing to choose from yet."""
        page = auth_client.get("/profile/testuser/edit").text

        assert "Link an account" in page
        assert 'name="platform"' not in page

    def test_picture_is_public_with_accounts_hidden(
        self, linked, client, db_session
    ) -> None:
        """Choosing a picture shows it, whatever else is hidden."""
        save_profile(linked._user, PLATFORM_STEAM)
        linked._user.avatar_platform = PLATFORM_STEAM
        linked._user.display_gamertags = False
        db_session.commit()

        assert "/static/img/" in client.get("/profile/testuser").text

    @pytest.mark.parametrize("platform", ["upload", "xbox"])
    def test_rejects_other_values(self, linked, db_session, platform) -> None:
        """Only linked platforms can be chosen."""
        save_profile(linked._user, PLATFORM_STEAM)

        self._choose(linked, platform, _token(linked))

        assert linked._user.avatar_platform is None

    @pytest.mark.parametrize(
        ("platform", "token", "message"),
        [
            ("steam", None, "Profile picture updated!"),
            ("xbox", None, "No picture of that account is available."),
            ("steam", "wrong", "This form has expired. Please try again."),
        ],
    )
    def test_answer_has_what_the_script_takes_over(
        self, linked, platform: str, token: str | None, message: str
    ) -> None:
        """One message, and one form with a valid token."""
        response = self._choose(linked, platform, token or _token(linked))

        assert "js/profile-picture.js" in response.text
        assert response.text.count("data-picture>") == 1
        assert response.text.count("data-picture-status>") == 1
        assert response.text.count('class="flash ') == 1
        assert f'role="status">{message}</div>' in response.text
        form = response.text.split("data-picture>")[1]
        assert 'name="csrf_token"' in form.split("data-picture-status>")[0]

    def test_login_page_has_a_message(self, client) -> None:
        """The script shows it if the login has expired."""
        response = self._choose(client, "steam", "")

        assert response.status_code == 200
        assert "data-picture" not in response.text
        assert "Please log in to access this page.</div>" in response.text

    def test_requires_csrf_token(self, linked) -> None:
        """A forged request changes nothing."""
        response = self._choose(linked, "steam", "wrong")

        assert "This form has expired" in response.text
        assert linked._user.avatar_platform is None

    def test_requires_login(self, client) -> None:
        """Anonymous visitors are sent to the login page."""
        response = client.post("/profile-picture", data={"platform": "steam"})

        assert response.status_code == 302
        assert "/login" in response.location
