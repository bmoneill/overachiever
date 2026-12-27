"""Tests for storing and showing the profiles of linked accounts."""

from __future__ import annotations

import re
from typing import Iterator
from unittest.mock import MagicMock, patch

import pytest
from flask.testing import FlaskClient

from src.api.profile import ProfileAPIError
from src.helpers.platform import PLATFORM_PSN, PLATFORM_STEAM, PLATFORM_XBOX
from src.helpers.platform_profile_backfill import backfill_platform_profiles
from src.helpers.platform_profiles import get_profile, save_profile
from src.models.platform_profile import PlatformProfile
from src.models.user import User

AVATAR = "https://images.example.com/avatar.png"

PLATFORMS = [
    (PLATFORM_XBOX, "xuid", "src.api.xbox.XboxProfileAPI"),
    (PLATFORM_STEAM, "steam_id", "src.api.steam.SteamProfileAPI"),
    (PLATFORM_PSN, "psn_id", "src.api.psn.PSNProfileAPI"),
]


@pytest.fixture()
def apis() -> Iterator[dict[int, MagicMock]]:
    """Replace the profile lookup of every platform."""
    patches = {
        platform: patch(f"{api}.fetch_profile", return_value=("Ben", AVATAR))
        for platform, _column, api in PLATFORMS
    }
    yield {platform: p.start() for platform, p in patches.items()}
    for p in patches.values():
        p.stop()


@pytest.fixture(autouse=True)
def fetch_image() -> Iterator[MagicMock]:
    """Keep pictures from being downloaded."""
    with patch("src.helpers.image_cache.fetch_image") as mock:
        yield mock


@pytest.mark.parametrize(("platform", "column", "_api"), PLATFORMS)
class TestSaveAndGet:
    """Tests for saving a profile and reading it back."""

    def test_stored_profile_needs_no_request(
        self,
        app,
        make_user,
        apis: dict[int, MagicMock],
        fetch_image: MagicMock,
        platform: int,
        column: str,
        _api: str,
    ) -> None:
        """Only saving contacts the API."""
        user = make_user(**{column: "1"})

        assert save_profile(user, platform)
        with app.test_request_context():
            profile = get_profile(user, platform)

        assert profile.name == "Ben"
        assert profile.image_url.startswith("/static/img/")
        apis[platform].assert_called_once_with("1")
        fetch_image.assert_called_once_with(AVATAR)

    def test_profile_of_other_account_is_ignored(
        self,
        make_user,
        apis: dict[int, MagicMock],
        platform: int,
        column: str,
        _api: str,
    ) -> None:
        """A profile does not outlive the link it belongs to."""
        user = make_user(**{column: "1"})
        save_profile(user, platform)
        setattr(user, column, "2")

        assert get_profile(user, platform) is None

    def test_failure_keeps_fallback_name(
        self,
        make_user,
        apis: dict[int, MagicMock],
        fetch_image: MagicMock,
        platform: int,
        column: str,
        _api: str,
    ) -> None:
        """An account can be linked while the API is unavailable."""
        apis[platform].side_effect = ProfileAPIError("limit")
        user = make_user(**{column: "1"})

        assert not save_profile(user, platform, "Ben")

        assert get_profile(user, platform).name == "Ben"
        assert get_profile(user, platform).image_url == ""
        fetch_image.assert_not_called()


def test_previous_owner_is_forgotten(
    db_session, make_user, apis: dict[int, MagicMock]
) -> None:
    """Only the current owner of an account keeps its profile."""
    first = make_user(xuid="1")
    save_profile(first, PLATFORM_XBOX)
    first.xuid = None
    second = make_user(xuid="1")

    save_profile(second, PLATFORM_XBOX)

    assert [r.user_id for r in PlatformProfile.query] == [second.id]


class TestBackfill:
    """Tests for accounts that were linked before."""

    def test_stores_missing_profiles_once(
        self, make_user, apis: dict[int, MagicMock]
    ) -> None:
        """A second run has nothing left to do."""
        make_user(xuid="1", steam_id="2", psn_id="3")
        make_user()

        assert backfill_platform_profiles().saved == 3
        assert backfill_platform_profiles().saved == 0

    def test_gives_up_on_a_failing_platform_only(
        self, make_user, apis: dict[int, MagicMock]
    ) -> None:
        """One unavailable API does not hold up the others."""
        apis[PLATFORM_XBOX].side_effect = ProfileAPIError("limit")
        for number in range(5):
            make_user(xuid=str(number))
        make_user(steam_id="9")

        result = backfill_platform_profiles()

        assert (result.saved, result.failed) == (1, 3)
        assert apis[PLATFORM_XBOX].call_count == 3


@pytest.mark.parametrize("path", ["/settings", "/profile/{}"])
def test_pages_do_not_contact_platforms(
    path: str,
    auth_client: FlaskClient,
    auth_user: User,
    db_session,
    apis: dict[int, MagicMock],
) -> None:
    """Regression test: the pictures were looked up on every view."""
    auth_user.xuid = auth_user.steam_id = auth_user.psn_id = "1"
    auth_user.display_gamertags = True
    for platform, _column, _api in PLATFORMS:
        apis[platform].return_value = (f"Player{platform}", AVATAR)
        save_profile(auth_user, platform)
        apis[platform].reset_mock()

    response = auth_client.get(path.format(auth_user.username))

    for platform, _column, _api in PLATFORMS:
        assert f"Player{platform}" in response.text
        apis[platform].assert_not_called()
    assert "/static/img/" in response.text


@pytest.mark.parametrize(
    ("platform", "column", "path"),
    [
        (PLATFORM_XBOX, "xuid", "/settings/xbox/unlink"),
        (PLATFORM_STEAM, "steam_id", "/settings/steam/unlink"),
        (PLATFORM_PSN, "psn_id", "/settings/psn/unlink"),
    ],
)
def test_unlink_forgets_profile(
    platform: int,
    column: str,
    path: str,
    auth_client: FlaskClient,
    auth_user: User,
    db_session,
    apis: dict[int, MagicMock],
) -> None:
    """Nothing is kept of an unlinked account."""
    setattr(auth_user, column, "1")
    save_profile(auth_user, platform)
    # Only the PSN route checks the token.
    page = auth_client.get("/settings").text
    token = re.search(r'name="csrf_token"\s+value="([^"]+)"', page)
    assert token

    auth_client.post(path, data={"csrf_token": token.group(1)})

    assert PlatformProfile.query.count() == 0
