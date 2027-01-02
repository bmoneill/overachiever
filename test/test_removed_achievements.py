"""Tests for achievements that a platform has removed or failed to report."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from flask.testing import FlaskClient

from src.api.achievement_api import AchievementAPIError
from src.api.sync import load_title_achievements, sync_title_achievements
from src.helpers.platform import PLATFORM_STEAM, PLATFORM_XBOX
from src.helpers.stats import load_history
from src.models.achievement import Achievement
from src.models.title import Title
from src.models.user import User
from src.models.user_achievement import UserAchievement


@pytest.fixture()
def player(make_user) -> User:
    """A player with a Steam and an Xbox account."""
    return make_user(username="alice", steam_id="7", xuid="9")


def _sync_steam(player: User, names: list[str], unlocked: set[str]) -> None:
    """Sync a Steam game with the given achievements."""
    schema = [{"name": name, "displayName": name} for name in names]
    progress = [
        {
            "apiname": name,
            "achieved": int(name in unlocked),
            "unlocktime": 1_700_000_000,
        }
        for name in names
    ]
    with patch(
        "src.api.steam.steam_get",
        side_effect=[
            {"game": {"availableGameStats": {"achievements": schema}}},
            {"playerstats": {"success": True, "achievements": progress}},
        ],
    ):
        sync_title_achievements(player, PLATFORM_STEAM, "42")


def _names(player: User) -> tuple[set[str], set[str]]:
    """Return the names of the unlocked and locked achievements."""
    unlocked, locked = load_title_achievements(player.id, PLATFORM_STEAM, "42")
    return {a.name for a in unlocked}, {a.name for a in locked}


def test_removed_achievement_is_not_left_to_unlock(player: User) -> None:
    """Regression test: the game could never reach 100%."""
    _sync_steam(player, ["a", "gone"], {"a"})

    _sync_steam(player, ["a"], {"a"})

    assert _names(player) == ({"a"}, set())
    assert Title.query.one().total_achievements == 1
    assert Achievement.query.count() == 2  # guides and pins refer to it


def test_unlocked_achievement_is_kept(player: User) -> None:
    """Removal does not take away what a player earned."""
    _sync_steam(player, ["a", "gone"], {"gone"})

    _sync_steam(player, ["a"], set())

    assert _names(player) == ({"gone"}, {"a"})


def test_returning_achievement_is_listed_again(player: User) -> None:
    """A later list that has it undoes the removal."""
    _sync_steam(player, ["a", "b"], set())
    _sync_steam(player, ["a"], set())

    _sync_steam(player, ["a", "b"], set())

    assert _names(player) == (set(), {"a", "b"})
    assert Title.query.one().total_achievements == 2


def test_pages_leave_out_removed_achievements(
    client: FlaskClient, player: User, make_user_title
) -> None:
    """Share pages, game pages and stats count what is still there."""
    _sync_steam(player, ["kept", "vanished"], {"kept"})
    title = Title.query.one()
    make_user_title(user=player, title=title)

    _sync_steam(player, ["kept"], {"kept"})

    share = client.get("/share/alice/steam/42").get_data(as_text=True)
    assert "completed 100%" in share
    page = client.get(f"/games/title/{title.id}").get_data(as_text=True)
    assert "vanished" not in page
    assert [c.title_id for c in load_history(player).completions] == [title.id]


def test_unreported_progress_keeps_unlocks(player: User) -> None:
    """Regression test: a failed Steam reply deleted the saved unlocks."""
    _sync_steam(player, ["a"], {"a"})

    with patch(
        "src.api.steam.steam_get",
        side_effect=[
            {"game": {"availableGameStats": {"achievements": [{"name": "a"}]}}},
            {"playerstats": {"success": False}},
        ],
    ):
        with pytest.raises(AchievementAPIError):
            sync_title_achievements(player, PLATFORM_STEAM, "42")

    assert UserAchievement.query.count() == 1


def test_empty_x360_player_part_keeps_unlocks(
    player: User, make_title, make_achievement, make_user_achievement
) -> None:
    """Regression test: all unlocks of an Xbox 360 game were deleted."""
    title = make_title(
        platform=PLATFORM_XBOX,
        platform_title_id="100",
        media_type="Xbox360Game",
    )
    earned = make_achievement(title=title, achievement_id="1")
    make_user_achievement(user=player, achievement=earned)

    with patch(
        "src.api.xbox.xbl_get",
        side_effect=[
            {"achievements": []},
            {"achievements": [{"id": "1", "name": "One"}]},
        ],
    ):
        sync_title_achievements(player, PLATFORM_XBOX, "100")

    assert UserAchievement.query.count() == 1
    assert not earned.removed
