"""Tests for how games without achievements are detected and listed."""

from __future__ import annotations

from typing import Callable
from unittest.mock import MagicMock, patch

import pytest
from flask.testing import FlaskClient

from src.api.sync import _sync_xbox_games
from src.helpers.platform import PLATFORM_STEAM, PLATFORM_XBOX
from src.models.title import Title

NONE_LABEL = b"No achievements available"
SOME_LABEL = b"<span>Achievements available</span>"


def _xbox_response(**achievement: int) -> dict:
    """Return a game list with one title that reports ``achievement``."""
    return {
        "titles": [
            {"titleId": 100, "name": "Game", "achievement": achievement}
        ]
    }


@pytest.mark.parametrize(
    ("achievement", "expected"),
    [
        ({"totalAchievements": 0, "totalGamerscore": 0}, True),
        ({"totalAchievements": 0, "totalGamerscore": 1000}, False),
        ({"currentAchievements": 2, "totalGamerscore": 0}, False),
        ({"totalAchievements": 5, "totalGamerscore": 0}, False),
        ({"totalAchievements": 0}, False),
    ],
)
@patch("src.api.sync.xbl_get")
def test_xbox_sync_detects_games_without_achievements(
    mock_get: MagicMock,
    achievement: dict[str, int],
    expected: bool,
    make_user: Callable,
) -> None:
    """Only a total gamerscore of 0 marks a game as having none."""
    mock_get.return_value = _xbox_response(**achievement)

    _sync_xbox_games(make_user(xuid="1"))

    assert Title.query.one().no_achievements is expected


@patch("src.api.sync.xbl_get")
def test_later_sync_updates_the_flag(
    mock_get: MagicMock, make_user: Callable
) -> None:
    """A game can gain achievements; a missing gamerscore changes nothing."""
    user = make_user(xuid="1")
    for achievement, expected in [
        ({"totalGamerscore": 0}, True),
        ({}, True),
        ({"totalGamerscore": 1000}, False),
    ]:
        mock_get.return_value = _xbox_response(**achievement)

        _sync_xbox_games(user)

        assert Title.query.one().no_achievements is expected


@pytest.mark.parametrize(
    ("platform", "no_achievements", "label"),
    [
        (PLATFORM_XBOX, True, NONE_LABEL),
        (PLATFORM_XBOX, False, SOME_LABEL),
        (PLATFORM_STEAM, False, NONE_LABEL),
    ],
)
@patch("src.routes.games.sync_user_games", return_value=[])
def test_games_list_label(
    _sync: MagicMock,
    platform: int,
    no_achievements: bool,
    label: bytes,
    client: FlaskClient,
    db_session,
    make_user: Callable,
    make_title: Callable,
    make_user_title: Callable,
) -> None:
    """The list says whether a game with a total of 0 has achievements."""
    user = make_user()
    title = make_title(
        platform=platform,
        total_achievements=0,
        no_achievements=no_achievements,
    )
    make_user_title(user, title)
    # Steam games without achievements are only listed if the game is also
    # on another platform.
    if platform == PLATFORM_STEAM:
        other = make_title(combined_into_id=title.id)
        make_user_title(user, other, current_achievements=1)
    db_session.commit()

    response = client.get(f"/games/{user.username}")

    assert label in response.data
    other_label = SOME_LABEL if label == NONE_LABEL else NONE_LABEL
    assert other_label not in response.data
