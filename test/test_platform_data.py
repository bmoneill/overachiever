"""Tests for what happens to synced data when an account is unlinked."""

from __future__ import annotations

import re
from typing import Callable
from unittest.mock import patch

import pytest
from flask.testing import FlaskClient

from src.api.achievement_api import AchievementAPIError, AchievementData
from src.api.sync import sync_title_achievements, sync_user_games
from src.helpers.account_link import claim_account, unlink_account
from src.helpers.platform import (
    ACCOUNT_COLUMNS,
    PLATFORM_ID_MAP,
    PLATFORM_PSN,
    PLATFORM_STEAM,
    PLATFORM_XBOX,
)
from src.helpers.platform_data import platforms_with_games
from src.models import db
from src.models.achievement import Achievement
from src.models.guide import Guide
from src.models.pinned_achievement import PinnedAchievement
from src.models.pinned_game import PinnedGame
from src.models.title import Title
from src.models.user import User
from src.models.user_achievement import UserAchievement
from src.models.user_title import UserTitle

ALL_PLATFORMS = {PLATFORM_PSN, PLATFORM_STEAM, PLATFORM_XBOX}
LINKED = {"xuid": "1", "steam_id": "2", "psn_id": "3"}


@pytest.fixture()
def game(db_session, make_title, make_achievement) -> dict[int, Achievement]:
    """An achievement of one game that is combined from all platforms."""
    main = make_title(platform=PLATFORM_XBOX)
    titles = [main] + [
        make_title(platform=platform, combined_into_id=main.id)
        for platform in (PLATFORM_STEAM, PLATFORM_PSN)
    ]
    achievements = {t.platform: make_achievement(title=t) for t in titles}
    db_session.commit()
    return achievements


@pytest.fixture()
def give(db_session, game) -> Callable[..., None]:
    """Return a function that gives a user the game, unlocked and pinned."""

    def _give(user: User, *platforms: int) -> None:
        for platform in platforms or ALL_PLATFORMS:
            achievement = game[platform]
            db_session.add_all(
                [
                    UserTitle(
                        user_id=user.id,
                        title_id=achievement.title_id,
                        current_achievements=platform + 1,
                    ),
                    UserAchievement(
                        user_id=user.id, achievement_id=achievement.id
                    ),
                    PinnedGame(user_id=user.id, title_id=achievement.title_id),
                    PinnedAchievement(
                        user_id=user.id, achievement_id=achievement.id
                    ),
                ]
            )
        user.achievement_count = 6
        db_session.commit()

    return _give


def _platforms(user: User) -> dict[type, set[int]]:
    """Return the platforms that the user has rows of, for each model."""
    found = {}
    for model in (UserTitle, PinnedGame):
        rows = model.query.filter_by(user_id=user.id)
        found[model] = {row.title.platform for row in rows}
    for model in (UserAchievement, PinnedAchievement):
        rows = model.query.filter_by(user_id=user.id)
        found[model] = {row.achievement.platform_id for row in rows}
    return found


def _assert_has(user: User, platforms: set[int]) -> None:
    """Check that the user has all kinds of rows of exactly ``platforms``."""
    assert set(map(frozenset, _platforms(user).values())) == {
        frozenset(platforms)
    }
    # The fixture gives as many achievements as this.
    assert user.achievement_count == sum(p + 1 for p in platforms)


@pytest.mark.parametrize("platform", sorted(ALL_PLATFORMS))
class TestUnlink:
    """Tests for unlinking an account in the settings."""

    def test_deletes_data_of_that_platform(
        self,
        auth_client: FlaskClient,
        auth_user: User,
        make_user,
        make_guide,
        give,
        platform: int,
    ) -> None:
        """Other platforms, other users and shared rows are left alone."""
        for column, account_id in LINKED.items():
            setattr(auth_user, column, account_id)
        other = make_user()
        make_guide(user=auth_user)
        give(auth_user)
        give(other)
        counts = [m.query.count() for m in (Title, Achievement, Guide)]

        token = re.search(
            r'name="csrf_token"\s+value="([^"]+)"',
            auth_client.get("/settings").text,
        )
        response = auth_client.post(
            f"/settings/{PLATFORM_ID_MAP[platform]}/unlink",
            data={"csrf_token": token.group(1)},
        )

        assert response.status_code == 302
        linked = {
            p for p, c in ACCOUNT_COLUMNS.items() if getattr(auth_user, c)
        }
        assert linked == ALL_PLATFORMS - {platform}
        _assert_has(auth_user, ALL_PLATFORMS - {platform})
        _assert_has(other, ALL_PLATFORMS)
        assert counts == [m.query.count() for m in (Title, Achievement, Guide)]

    def test_account_claimed_by_another_user(
        self, make_user, give, platform: int
    ) -> None:
        """The one who had it before loses what came from it."""
        previous, owner = make_user(**LINKED), make_user()
        give(previous)
        column = ACCOUNT_COLUMNS[platform]

        claim_account(owner, column, LINKED[column])

        assert getattr(previous, column) is None
        assert getattr(owner, column) == LINKED[column]
        _assert_has(previous, ALL_PLATFORMS - {platform})


class TestLink:
    """Tests for data that is there when an account is linked."""

    def test_data_of_an_earlier_account_is_deleted(
        self, make_user, give
    ) -> None:
        """Regression test: both histories were mixed."""
        user = make_user()
        give(user)

        claim_account(user, "steam_id", "2")

        assert user.steam_id == "2"
        _assert_has(user, ALL_PLATFORMS - {PLATFORM_STEAM})

    def test_linking_the_same_account_again_keeps_it(
        self, make_user, give
    ) -> None:
        """The account can be verified twice, in two tabs."""
        user = make_user(steam_id="2")
        give(user)

        claim_account(user, "steam_id", "2")

        assert user.steam_id == "2"
        _assert_has(user, ALL_PLATFORMS)

    def test_unlinked_in_another_tab(self, make_user, run_before_query) -> None:
        """What was loaded before does not decide whether it is linked."""
        user = make_user(steam_id="2")
        db.session.commit()
        assert user.steam_id == "2"
        done = run_before_query(
            "SELECT count(*)", "UPDATE users SET steam_id = NULL"
        )

        claim_account(user, "steam_id", "2")

        assert done
        db.session.expire_all()
        assert user.steam_id == "2"


class TestRunningSync:
    """A sync that ends after the account was unlinked saves nothing."""

    @staticmethod
    def _steam(meanwhile: Callable[[], None]) -> Callable[..., dict]:
        """Return a stand-in for Steam, which is slower than ``meanwhile``."""

        def get(path: str, params: dict | None = None) -> dict:
            if "GetOwnedGames" not in path:
                return {"games": []}
            meanwhile()
            return {"games": [{"appid": 1, "name": "G1"}]}

        return get

    def test_library(self, app, make_user) -> None:
        """The games do not come back, and the visitor learns why."""
        user = make_user(steam_id="2")
        db.session.commit()
        steam = self._steam(lambda: unlink_account(user, PLATFORM_STEAM))

        with (
            app.test_request_context(),
            patch("src.api.sync.steam_get", steam),
        ):
            errors = sync_user_games(user)

        assert errors == ["Steam: The account is no longer linked."]
        assert UserTitle.query.count() == Title.query.count() == 0

    def test_library_after_linking_another_account(
        self, app, make_user
    ) -> None:
        """The games of the first account are not added to the second."""
        user = make_user(steam_id="2")
        db.session.commit()
        steam = self._steam(lambda: claim_account(user, "steam_id", "5"))

        with (
            app.test_request_context(),
            patch("src.api.sync.steam_get", steam),
        ):
            assert sync_user_games(user)

        assert user.steam_id == "5"
        assert UserTitle.query.count() == 0

    @pytest.mark.parametrize("is_known", [True, False])
    def test_achievements(
        self, app, make_user, make_title, is_known: bool
    ) -> None:
        """The same goes for the achievements of a game."""
        user = make_user(steam_id="2")
        if is_known:
            make_title(platform=PLATFORM_STEAM, platform_title_id="1")
        db.session.commit()

        def fetch(*_args: str) -> list[AchievementData]:
            unlink_account(user, PLATFORM_STEAM)
            return [AchievementData(achievement_id="A", unlocked=True)]

        with (
            app.test_request_context(),
            patch(
                "src.api.sync.SteamAchievementAPI"
                ".get_user_achievements_for_title",
                side_effect=fetch,
            ),
            pytest.raises(AchievementAPIError, match="no longer linked"),
        ):
            sync_title_achievements(user, PLATFORM_STEAM, "1")

        assert UserAchievement.query.count() == Achievement.query.count() == 0


class TestSettingsPage:
    """Tests for how the settings explain this."""

    def test_warning(
        self, auth_client: FlaskClient, auth_user: User, db_session
    ) -> None:
        """Users know what is deleted before they unlink an account."""
        auth_user.steam_id = "2"
        db_session.commit()

        page = " ".join(auth_client.get("/settings").text.split())

        warning = "deletes the games, achievements and pins that came from"
        assert warning in page
        assert "You still have games" not in page

    def test_leftover_games(
        self, auth_client: FlaskClient, auth_user: User, give
    ) -> None:
        """Accounts could be unlinked without deleting what came from them."""
        give(auth_user, PLATFORM_STEAM)

        before = auth_client.get("/settings").text
        auth_client.post("/settings/steam/unlink")
        after = auth_client.get("/settings").text

        assert before.count("You still have games") == 1
        assert "Delete games, achievements and pins from Steam" in before
        assert "You still have games" not in after
        assert platforms_with_games(auth_user.id) == set()
