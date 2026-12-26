"""Tests for :mod:`src.helpers.hidden_backfill`."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.api.achievement_api import AchievementAPIError
from src.api.steam import SteamAchievementAPI
from src.helpers.hidden_backfill import (
    HiddenBackfillResult,
    backfill_hidden_achievements,
)
from src.helpers.platform import PLATFORM_STEAM


@pytest.fixture()
def achievements(make_title, make_achievement):
    """A hidden and a visible achievement, neither marked."""
    title = make_title(platform=PLATFORM_STEAM, platform_title_id="42")
    return (
        make_achievement(title=title, achievement_id="secret"),
        make_achievement(title=title, achievement_id="visible"),
    )


def test_marks_hidden_achievements(db_session, achievements) -> None:
    """Only achievements which Steam reports as hidden are marked."""
    fetch = MagicMock(return_value={"secret"})

    result = backfill_hidden_achievements(fetch)

    secret, visible = achievements
    assert secret.locked_description == "Hidden achievement."
    assert visible.locked_description is None
    assert result == HiddenBackfillResult(updated=1)
    fetch.assert_called_once_with("42")


def test_dry_run_changes_nothing(db_session, achievements) -> None:
    """A dry run only counts."""
    result = backfill_hidden_achievements(
        MagicMock(return_value={"secret"}), dry_run=True
    )

    assert achievements[0].locked_description is None
    assert result == HiddenBackfillResult(updated=1)


def test_reports_failed_games(db_session, achievements) -> None:
    """A game which cannot be fetched does not stop the run."""
    fetch = MagicMock(side_effect=AchievementAPIError("down"))

    result = backfill_hidden_achievements(fetch)

    assert result == HiddenBackfillResult(failed_titles=1)


def test_hidden_ids_come_from_the_schema() -> None:
    """The Steam schema flags hidden achievements."""
    schema = [{"name": "secret", "hidden": 1}, {"name": "visible"}]
    api = SteamAchievementAPI()

    with patch.object(api, "_fetch_title_schema", return_value=schema):
        assert api.get_hidden_achievement_ids("42") == {"secret"}
