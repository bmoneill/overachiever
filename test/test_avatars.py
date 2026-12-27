"""Tests for profile pictures taken from linked platform accounts."""

from __future__ import annotations

from typing import Iterator
from unittest.mock import MagicMock, patch

import pytest

from src.api.profile import ProfileAPIError
from src.helpers.account_link import claim_account
from src.helpers.avatars import (
    get_avatar_choices,
    get_avatar_url,
    set_avatar,
)
from src.helpers.platform import PLATFORM_PSN, PLATFORM_STEAM, PLATFORM_XBOX
from src.helpers.platform_profiles import (
    delete_profile,
    get_profile,
    save_profile,
)
from src.helpers.profile_fetches import (
    ABANDONED_AFTER,
    INTERVAL,
    claim,
    last_result,
)
from src.models import db
from src.models.platform_profile import PlatformProfile
from src.models.user import User

AVATAR = "https://images.example.com/avatar.png"
NEW_AVATAR = "https://images.example.com/new.png"

PLATFORMS = [
    (PLATFORM_XBOX, "xbox", "xuid", "src.api.xbox.XboxProfileAPI"),
    (PLATFORM_STEAM, "steam", "steam_id", "src.api.steam.SteamProfileAPI"),
    (PLATFORM_PSN, "psn", "psn_id", "src.api.psn.PSNProfileAPI"),
]


@pytest.fixture()
def apis() -> Iterator[dict[int, MagicMock]]:
    """Replace the profile lookup of every platform."""
    patches = {
        platform: patch(f"{api}.fetch_profile", return_value=("Ben", AVATAR))
        for platform, _slug, _column, api in PLATFORMS
    }
    yield {platform: p.start() for platform, p in patches.items()}
    for p in patches.values():
        p.stop()


@pytest.fixture(autouse=True)
def refresh_image() -> Iterator[MagicMock]:
    """Keep pictures from being downloaded."""
    with patch("src.helpers.image_cache.refresh_image") as mock:
        yield mock


@pytest.fixture()
def clock() -> Iterator[MagicMock]:
    """Control the time that the daily limit goes by."""
    with patch("src.helpers.profile_fetches.time.time") as mock:
        mock.return_value = 1_000_000
        yield mock


def _store(user: User, platform: int, account_id: str = "1") -> None:
    """Store the profile of a linked account, as linking does."""
    db.session.add(
        PlatformProfile(
            user_id=user.id,
            platform=platform,
            account_id=account_id,
            name="Ben",
            avatar_url=AVATAR,
            fetched=True,
        )
    )
    db.session.commit()


@pytest.mark.parametrize(("platform", "slug", "column", "_api"), PLATFORMS)
class TestSetAvatar:
    """Tests for choosing a picture on each platform."""

    def test_chooses_picture_of_linked_account(
        self, app, make_user, apis, platform, slug, column, _api
    ) -> None:
        """The picture is fetched and becomes the profile picture."""
        user = make_user(**{column: "1"})

        with app.test_request_context():
            assert set_avatar(user, platform)
            assert get_avatar_url(user).startswith("/static/img/")

        apis[platform].assert_called_once_with("1", fresh=True)

    def test_rejects_unlinked_platform(
        self, make_user, apis, platform, slug, column, _api
    ) -> None:
        """Nothing is fetched or saved without a linked account."""
        user = make_user()

        assert not set_avatar(user, platform)
        assert user.avatar_platform is None
        apis[platform].assert_not_called()

    def test_unlinking_ends_the_choice(
        self, make_user, apis, platform, slug, column, _api
    ) -> None:
        """Linking again later does not bring the picture back."""
        user = make_user(**{column: "1"}, avatar_platform=platform)

        delete_profile(user, platform)

        assert user.avatar_platform is None

    def test_unlinking_ends_a_choice_saved_meanwhile(
        self, make_user, run_before_query, apis, platform, slug, column, _api
    ) -> None:
        """Regression test: only the choice loaded before was ended."""
        user = make_user(**{column: "1"})
        _store(user, platform)
        assert user.avatar_platform is None
        # Another request saves the choice before this one changes anything.
        done = run_before_query(
            f"UPDATE users SET {column}",
            f"UPDATE users SET avatar_platform = {platform}",
        )

        setattr(user, column, None)
        delete_profile(user, platform)
        db.session.commit()

        assert done
        assert user.avatar_platform is None

    def test_claimed_account_ends_the_choice(
        self, make_user, apis, platform, slug, column, _api
    ) -> None:
        """A user who loses an account loses its picture."""
        previous = make_user(**{column: "1"}, avatar_platform=platform)
        owner = make_user()

        claim_account(owner, column, "1")

        assert previous.avatar_platform is None


class TestPictures:
    """Tests for what happens to the picture afterwards."""

    def test_keeps_stored_picture_if_platform_fails(
        self, app, make_user, apis
    ) -> None:
        """An outage does not keep users from choosing."""
        user = make_user(steam_id="1")
        _store(user, PLATFORM_STEAM)
        apis[PLATFORM_STEAM].side_effect = ProfileAPIError("down")

        with app.test_request_context():
            assert set_avatar(user, PLATFORM_STEAM)
            assert get_avatar_url(user)

    def test_rejects_account_without_picture(self, make_user, apis) -> None:
        """There has to be a picture to choose."""
        apis[PLATFORM_STEAM].return_value = ("Ben", "")
        user = make_user(steam_id="1")

        assert not set_avatar(user, PLATFORM_STEAM)
        assert user.avatar_platform is None

    def test_saving_next_day_picks_up_new_picture(
        self, app, make_user, apis, clock
    ) -> None:
        """A day later the picture is retrieved anew."""
        user = make_user(steam_id="1")
        with app.test_request_context():
            set_avatar(user, PLATFORM_STEAM)
            before = get_avatar_url(user)
            apis[PLATFORM_STEAM].return_value = ("Ben", NEW_AVATAR)
            clock.return_value += INTERVAL
            set_avatar(user, PLATFORM_STEAM)

            assert get_avatar_url(user) != before

    def test_retrieved_once_a_day(
        self, make_user, apis, app, clock, refresh_image
    ) -> None:
        """Saving again within a day asks neither the API nor for the image."""
        user = make_user(steam_id="1")

        with app.test_request_context():
            assert set_avatar(user, PLATFORM_STEAM)
            clock.return_value += INTERVAL - 1
            assert set_avatar(user, PLATFORM_STEAM)

            assert apis[PLATFORM_STEAM].call_count == 1
            refresh_image.assert_called_once_with(AVATAR)

            clock.return_value += 1
            assert set_avatar(user, PLATFORM_STEAM)

        assert apis[PLATFORM_STEAM].call_count == 2
        assert refresh_image.call_count == 2

    def test_relinking_does_not_retrieve_again(
        self, app, make_user, apis, clock, refresh_image
    ) -> None:
        """Unlinking is no way around the limit."""
        user = make_user(steam_id="1")
        save_profile(user, PLATFORM_STEAM)
        delete_profile(user, PLATFORM_STEAM)
        db.session.commit()

        assert save_profile(user, PLATFORM_STEAM)

        assert apis[PLATFORM_STEAM].call_count == 1
        refresh_image.assert_called_once_with(AVATAR)
        with app.test_request_context():
            assert get_avatar_choices(user)

    def test_failure_does_not_count(self, make_user, apis, clock) -> None:
        """A failed request can be repeated at once."""
        apis[PLATFORM_STEAM].side_effect = ProfileAPIError("down")
        user = make_user(steam_id="1")
        assert not save_profile(user, PLATFORM_STEAM)
        apis[PLATFORM_STEAM].side_effect = None

        assert save_profile(user, PLATFORM_STEAM)

    @pytest.mark.parametrize(
        ("waited", "allowed"), [(0, False), (ABANDONED_AFTER, True)]
    )
    def test_unfinished_request(
        self, db_session, clock, waited, allowed
    ) -> None:
        """A request that never finished does not block for a day."""
        assert claim(PLATFORM_STEAM, "1")
        clock.return_value += waited

        assert claim(PLATFORM_STEAM, "1") is allowed

    def test_unfinished_repeated_request(self, make_user, apis, clock) -> None:
        """Regression test: the last answer made it block for a day."""
        save_profile(make_user(steam_id="1"), PLATFORM_STEAM)
        clock.return_value += INTERVAL
        assert claim(PLATFORM_STEAM, "1")
        assert not claim(PLATFORM_STEAM, "1")
        clock.return_value += ABANDONED_AFTER

        assert claim(PLATFORM_STEAM, "1")

    def test_linking_during_the_request_of_a_previous_holder(
        self, app, make_user, apis
    ) -> None:
        """Regression test: the new owner got a stand-in without picture."""
        previous, owner = make_user(steam_id="1"), make_user()

        def claimed_meanwhile(
            _account_id: str, fresh: bool = False
        ) -> tuple[str, str]:
            """Answer after the owner has linked the account."""
            apis[PLATFORM_STEAM].side_effect = None
            claim_account(owner, "steam_id", "1")
            assert save_profile(owner, PLATFORM_STEAM, "Steam account")
            return "Ben", AVATAR

        apis[PLATFORM_STEAM].side_effect = claimed_meanwhile
        save_profile(previous, PLATFORM_STEAM)

        with app.test_request_context():
            profile = get_profile(owner, PLATFORM_STEAM)
            assert (profile.name, bool(profile.image_url)) == ("Ben", True)
            assert get_profile(previous, PLATFORM_STEAM) is None

    def test_failure_keeps_the_answer_of_another_request(
        self, make_user, apis
    ) -> None:
        """A request that fails late does not undo one that succeeded."""
        previous, owner = make_user(steam_id="1"), make_user()

        def claimed_meanwhile(
            _account_id: str, fresh: bool = False
        ) -> tuple[str, str]:
            """Fail after the owner has linked the account."""
            apis[PLATFORM_STEAM].side_effect = None
            claim_account(owner, "steam_id", "1")
            save_profile(owner, PLATFORM_STEAM)
            raise ProfileAPIError("down")

        apis[PLATFORM_STEAM].side_effect = claimed_meanwhile
        save_profile(previous, PLATFORM_STEAM)

        assert last_result(PLATFORM_STEAM, "1") == ("Ben", AVATAR)

    def test_saving_twice_at_once_asks_once(self, app, make_user, apis) -> None:
        """The second request uses the stored picture meanwhile."""
        user = make_user(steam_id="1")
        _store(user, PLATFORM_STEAM)
        assert claim(PLATFORM_STEAM, "1")

        with app.test_request_context():
            assert set_avatar(user, PLATFORM_STEAM)
            assert get_avatar_url(user)

        apis[PLATFORM_STEAM].assert_not_called()

    def test_removing_the_picture(self, make_user, apis) -> None:
        """No platform means no picture, and nothing is fetched."""
        user = make_user(steam_id="1", avatar_platform=PLATFORM_STEAM)

        assert set_avatar(user, None)
        assert user.avatar_platform is None
        apis[PLATFORM_STEAM].assert_not_called()

    def test_choices_are_linked_accounts(self, app, make_user) -> None:
        """Only linked accounts are offered."""
        user = make_user(steam_id="1")
        _store(user, PLATFORM_STEAM)
        _store(user, PLATFORM_XBOX)  # Stale: no Xbox account is linked.

        with app.test_request_context():
            choices = get_avatar_choices(user)

        assert [c.platform_id for c in choices] == [PLATFORM_STEAM]

    def test_choices_include_accounts_without_picture(
        self, app, make_user
    ) -> None:
        """Regression test: their picture could never be retrieved."""
        user = make_user(steam_id="1", psn_id="2")
        _store(user, PLATFORM_STEAM)
        PlatformProfile.query.one().avatar_url = ""
        db.session.commit()

        with app.test_request_context():
            choices = get_avatar_choices(user)

        assert [(c.platform_id, c.name, c.image_url) for c in choices] == [
            (PLATFORM_STEAM, "Ben", ""),
            (PLATFORM_PSN, "", ""),
        ]
