"""Tests for :mod:`src.helpers.stats`."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from src.helpers.stats import (
    PeriodStats,
    get_periods,
    get_shared_period,
    load_achievements_of,
    load_games_of,
    load_history,
    select_period,
)

NOW = datetime(2026, 6, 15, 12, tzinfo=timezone.utc)


def _ago(**delta: float) -> str:
    """Return the timestamp of a moment before ``NOW``."""
    return (NOW - timedelta(**delta)).isoformat()


@pytest.fixture()
def player(make_user):
    """A player without any unlocks."""
    return make_user()


@pytest.fixture()
def unlock_game(player, make_title, make_achievement, make_user_achievement):
    """
    Return a function that makes a game and unlocks some of it.

    It takes the unlock times, and the number of achievements of the game.
    """

    def _unlock(times: list[str | None], total: int | None = None, **title):
        count = len(times) if total is None else total
        game = make_title(total_achievements=count, **title)
        achievements = [make_achievement(title=game) for _ in range(count)]
        for achievement, time in zip(achievements, times):
            make_user_achievement(
                user=player, achievement=achievement, time_unlocked=time
            )
        return game

    return _unlock


def _by_key(player) -> dict[str, PeriodStats]:
    """Return the stats of a player by the key of their period."""
    return {p.key: p for p in get_periods(load_history(player, NOW))}


def _counts(period: PeriodStats) -> tuple[int, int]:
    """Return the numbers of unlocks and completed games of a period."""
    return len(period.unlocks), len(period.completions)


def test_without_unlocks(player) -> None:
    """The current year is offered even if nothing was ever unlocked."""
    periods = get_periods(load_history(player, NOW))

    assert [p.key for p in periods] == ["7d", "14d", "30d", "2026"]
    assert all(_counts(p) == (0, 0) for p in periods)


def test_periods(player, unlock_game) -> None:
    """Each unlock counts in every period that includes it."""
    for days in (1, 10, 20, 100, 400):
        unlock_game([_ago(days=days)], total=2)

    stats = _by_key(player)

    assert list(stats) == ["7d", "14d", "30d", "2026", "2025"]
    assert [len(p.unlocks) for p in stats.values()] == [1, 2, 3, 4, 1]


def test_period_boundary(player, unlock_game) -> None:
    """A period includes the moment it starts at, but nothing before."""
    unlock_game([_ago(days=7), _ago(days=7, seconds=1)], total=3)

    assert len(_by_key(player)["7d"].unlocks) == 1


def test_years_are_in_utc(player, unlock_game) -> None:
    """An offset does not move an unlock into another year."""
    unlock_game(["2026-01-01T00:30:00+01:00", "2025-06-01T00:00:00"], total=3)

    assert len(_by_key(player)["2025"].unlocks) == 2


def test_platform_timestamp_formats(player, unlock_game) -> None:
    """Xbox sends seven decimals and a Z."""
    unlock_game(["2026-06-14T10:11:12.1234567Z"])

    assert _counts(_by_key(player)["7d"]) == (1, 1)


def test_completed_at_the_last_unlock(player, unlock_game) -> None:
    """A game counts where its last achievement was unlocked."""
    game = unlock_game([_ago(days=400), _ago(days=2)])

    stats = _by_key(player)

    assert _counts(stats["7d"]) == (1, 1)
    assert _counts(stats["2025"]) == (1, 0)
    [completion] = stats["2026"].completions
    assert completion.title_id == game.id


def test_incomplete_game(player, unlock_game) -> None:
    """A game missing an achievement is not completed."""
    unlock_game([_ago(days=1)], total=2)

    assert _counts(_by_key(player)["7d"]) == (1, 0)


def test_total_reported_by_the_platform(
    player, db_session, unlock_game
) -> None:
    """Achievements that are not saved yet are still missing."""
    game = unlock_game([_ago(days=1)])
    game.total_achievements = 2
    db_session.flush()

    assert _counts(_by_key(player)["7d"]) == (1, 0)


@pytest.mark.parametrize(
    "unknown", [None, "", "0001-01-01T00:00:00Z", "not a date"]
)
def test_unknown_times(player, unlock_game, unknown: str | None) -> None:
    """Undated unlocks are not listed, but count towards completion."""
    unlock_game([unknown, _ago(days=1)])
    unlock_game([unknown])

    assert _counts(_by_key(player)["7d"]) == (1, 1)


def test_other_players_are_ignored(
    player, make_user_achievement, make_title, make_achievement
) -> None:
    """Only the player's own unlocks count."""
    make_user_achievement(
        achievement=make_achievement(title=make_title(total_achievements=1)),
        time_unlocked=_ago(days=1),
    )

    assert _counts(_by_key(player)["7d"]) == (0, 0)


def test_loading_keeps_the_order(player, unlock_game) -> None:
    """Achievements and games come newest first."""
    old = unlock_game([_ago(days=3)])
    new = unlock_game([_ago(days=1)])

    week = _by_key(player)["7d"]

    assert [g for g, _ in load_games_of(week.completions)] == [new, old]
    assert [a.title for a, _ in load_achievements_of(week.unlocks)] == [
        new,
        old,
    ]


@pytest.mark.parametrize(
    "key, expected",
    [(None, "30d"), ("", "30d"), ("junk", "30d"), ("2026", "2026")],
)
def test_select_period(player, key: str | None, expected: str) -> None:
    """Unknown periods fall back to the default one."""
    periods = get_periods(load_history(player, NOW))

    assert select_period(periods, key).key == expected


def test_future_times(player, unlock_game) -> None:
    """Regression test: these counted as recent and made up a future year."""
    unlock_game([_ago(days=-400), _ago(days=1)])
    unlock_game([_ago(seconds=-1)], total=2)

    stats = _by_key(player)

    assert list(stats) == ["7d", "14d", "30d", "2026"]
    assert [_counts(p) for p in stats.values()] == [(1, 1)] * 4


def test_unlock_at_this_moment(player, unlock_game) -> None:
    """The current moment is not in the future."""
    unlock_game([_ago()])

    assert _counts(_by_key(player)["7d"]) == (1, 1)


@pytest.mark.parametrize(
    "reported, expected", [(None, False), (0, False), (1, False), (2, True)]
)
def test_partial_history(
    player,
    unlock_game,
    make_user_title,
    reported: int | None,
    expected: bool,
) -> None:
    """The library can report more unlocks than were saved, or fewer."""
    game = unlock_game([_ago(days=1)], total=3)
    make_user_title(user=player, title=game, current_achievements=reported)

    assert load_history(player, NOW).is_partial is expected


def test_partial_without_any_unlocks(
    player, make_title, make_user_title
) -> None:
    """A game whose page was never opened makes the numbers too low."""
    make_user_title(title=make_title(), current_achievements=5)
    assert not load_history(player, NOW).is_partial

    make_user_title(user=player, title=make_title(), current_achievements=5)
    assert load_history(player, NOW).is_partial


def test_shared_period_keeps_its_numbers(player, unlock_game) -> None:
    """Regression test: a shared link led to other days each time."""
    unlock_game([_ago(days=7)])
    unlock_game([_ago(days=1)], total=2)
    unlock_game([_ago()])
    link = _by_key(player)["7d"].fixed_url_args(NOW)

    later = NOW + timedelta(days=8)
    unlock_game([_ago(days=-2)])
    history = load_history(player, later)
    shared = get_shared_period(history, link["period"], link["until"])

    assert link == {"period": "7d", "until": "20260615T120000Z"}
    assert shared is not None
    assert shared.label == "7 days to 2026-06-15"
    assert _counts(shared) == (3, 2)
    assert _counts(get_periods(history)[0]) == (1, 1)
    # Sharing it again does not move it.
    assert shared.url_args == shared.fixed_url_args(later) == link


def test_years_need_no_end(player) -> None:
    """The link to a year names the year only."""
    assert _by_key(player)["2026"].fixed_url_args(NOW) == {"period": "2026"}


@pytest.mark.parametrize(
    "key, until",
    [
        ("7d", None),
        ("7d", ""),
        ("7d", "junk"),
        ("7d", "20260615T120001Z"),
        ("7d", "00010101T000000Z"),
        ("7d", "9999-12-31T23:59:59-10:00"),
        ("2026", "20260601T000000Z"),
        ("junk", "20260601T000000Z"),
        (None, "20260601T000000Z"),
    ],
)
def test_invalid_shared_period(
    player, key: str | None, until: str | None
) -> None:
    """Links can be edited, so their end may be missing or impossible."""
    assert get_shared_period(load_history(player, NOW), key, until) is None
