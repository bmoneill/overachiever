"""Tests for storing and showing the profiles of linked accounts."""

from __future__ import annotations

import re
from typing import Callable, Iterator
from unittest.mock import MagicMock, patch

import pytest
from flask.testing import FlaskClient
from http_fakes import make_response

from src.api.profile import ProfileAPIError
from src.api.steam import SteamProfileAPI
from src.api.xbox import XboxProfileAPI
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
def refresh_image() -> Iterator[MagicMock]:
    """Keep pictures from being downloaded."""
    with patch("src.helpers.image_cache.refresh_image") as mock:
        yield mock


@pytest.mark.parametrize(("platform", "column", "_api"), PLATFORMS)
class TestSaveAndGet:
    """Tests for saving a profile and reading it back."""

    def test_stored_profile_needs_no_request(
        self,
        app,
        make_user,
        apis: dict[int, MagicMock],
        refresh_image: MagicMock,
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
        apis[platform].assert_called_once_with("1", fresh=True)
        refresh_image.assert_called_once_with(AVATAR)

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
        refresh_image: MagicMock,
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
        refresh_image.assert_not_called()


def test_profile_without_name_counts_as_failure(
    make_user, apis: dict[int, MagicMock], refresh_image: MagicMock
) -> None:
    """Regression test: it was reported as saved, but nothing was stored."""
    apis[PLATFORM_PSN].return_value = ("", AVATAR)
    user = make_user(psn_id="1")

    result = backfill_platform_profiles()

    assert (result.saved, result.failed) == (0, 1)
    assert not save_profile(user, PLATFORM_PSN, "Ben")
    assert get_profile(user, PLATFORM_PSN).name == "Ben"
    refresh_image.assert_not_called()


def test_account_unlinked_during_fetch_is_not_saved(
    db_session, make_user, apis: dict[int, MagicMock]
) -> None:
    """A slow save does not bring back an unlinked account."""
    user = make_user(steam_id="1")

    def unlinked_meanwhile(
        account_id: str, fresh: bool = False
    ) -> tuple[str, str]:
        user.steam_id = None
        db_session.commit()
        return "Ben", AVATAR

    apis[PLATFORM_STEAM].side_effect = unlinked_meanwhile

    save_profile(user, PLATFORM_STEAM)

    assert PlatformProfile.query.count() == 0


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

    def test_failures_do_not_stop_later_accounts(
        self, make_user, apis: dict[int, MagicMock]
    ) -> None:
        """Regression test: broken accounts held up all later ones."""

        def fetch(account_id: str, fresh: bool = False) -> tuple[str, str]:
            if account_id != "4":
                raise ProfileAPIError("private")
            return "Ben", AVATAR

        apis[PLATFORM_XBOX].side_effect = fetch
        for number in range(5):
            make_user(xuid=str(number))

        result = backfill_platform_profiles()

        assert (result.saved, result.failed) == (1, 4)

    def test_profile_without_picture_is_not_fetched_again(
        self, make_user, apis: dict[int, MagicMock]
    ) -> None:
        """Regression test: such accounts were fetched on every run."""
        apis[PLATFORM_XBOX].return_value = ("Ben", "")
        make_user(xuid="1")

        assert backfill_platform_profiles().saved == 1
        assert backfill_platform_profiles().saved == 0

    def test_fallback_name_is_fetched_later(
        self, make_user, apis: dict[int, MagicMock]
    ) -> None:
        """A profile stored during an outage is completed afterwards."""
        apis[PLATFORM_XBOX].side_effect = ProfileAPIError("down")
        user = make_user(xuid="1")
        save_profile(user, PLATFORM_XBOX, "Old")
        apis[PLATFORM_XBOX].side_effect = None

        assert backfill_platform_profiles().saved == 1
        assert get_profile(user, PLATFORM_XBOX).name == "Ben"


def test_account_unlinked_before_fetch(
    make_user, apis: dict[int, MagicMock]
) -> None:
    """Regression test: another request may unlink it right after linking."""
    assert not save_profile(make_user(), PLATFORM_STEAM, "Steam account")

    apis[PLATFORM_STEAM].assert_not_called()
    assert PlatformProfile.query.count() == 0


def test_account_claimed_during_fetch_is_left_alone(
    db_session, make_user, apis: dict[int, MagicMock]
) -> None:
    """Regression test: a slow save removed the new owner's profile."""
    slow = make_user(xuid="1")
    owner = make_user()

    def claimed_meanwhile(
        account_id: str, fresh: bool = False
    ) -> tuple[str, str]:
        apis[PLATFORM_XBOX].side_effect = None
        slow.xuid = None
        owner.xuid = account_id
        save_profile(owner, PLATFORM_XBOX)
        return "Stale", AVATAR

    apis[PLATFORM_XBOX].side_effect = claimed_meanwhile

    save_profile(slow, PLATFORM_XBOX)

    assert [(r.user_id, r.name) for r in PlatformProfile.query] == [
        (owner.id, "Ben")
    ]


@pytest.mark.parametrize(
    ("api", "body"),
    [
        (
            SteamProfileAPI,
            lambda name: {"response": {"players": [{"personaname": name}]}},
        ),
        (
            XboxProfileAPI,
            lambda name: {
                "profileUsers": [
                    {"settings": [{"id": "Gamertag", "value": name}]}
                ]
            },
        ),
    ],
)
def test_fresh_fetch_skips_the_cache(
    api: type,
    body: Callable[[str], dict],
    db_session,
    mock_steam_api_key,
    mock_openxbl_api_key,
) -> None:
    """Regression test: a relink stored what was cached before it."""
    response = make_response(200, body("Old"))
    with patch("requests.request", return_value=response):
        assert api().fetch_profile("1")[0] == "Old"
        response = make_response(200, body("New"))
        with patch("requests.request", return_value=response):
            assert api().fetch_profile("1")[0] == "Old"
            assert api().fetch_profile("1", fresh=True)[0] == "New"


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
