"""Tests for :mod:`src.helpers.library_games`."""

from __future__ import annotations

from src.helpers.library_games import combine_library
from src.helpers.platform import PLATFORM_STEAM, PLATFORM_XBOX


def test_progress_is_kept_per_platform(
    make_user, make_title, make_user_title
) -> None:
    """One game is returned, led by the platform with the most progress."""
    user = make_user()
    xbox = make_title(platform=PLATFORM_XBOX, name="Halo", image_url=None)
    steam = make_title(
        platform=PLATFORM_STEAM, combined_into_id=xbox.id, image_url="/a.png"
    )
    rows = [
        make_user_title(
            user, xbox, current_achievements=2, last_played="2025-01-01"
        ),
        make_user_title(user, steam, current_achievements=7),
        make_user_title(user, make_title(name="Other")),
    ]

    halo, other = combine_library(rows)

    assert halo.name == "Halo"
    assert halo.platforms == ["steam", "xbox"]
    assert halo.main is rows[1]
    assert halo.image_url == "/a.png"
    assert halo.last_played == "2025-01-01"
    assert other.entries == [rows[2]]


def test_steam_games_without_achievements(make_title, make_user_title) -> None:
    """They only count if the game is also on another platform."""
    xbox = make_title(platform=PLATFORM_XBOX, total_achievements=0)
    combined, alone = (
        make_user_title(
            title=make_title(
                platform=PLATFORM_STEAM,
                total_achievements=0,
                combined_into_id=game_id,
            )
        )
        for game_id in (xbox.id, None)
    )
    games = combine_library([make_user_title(title=xbox), combined, alone])

    assert [game.has_achievements for game in games] == [True, False]
