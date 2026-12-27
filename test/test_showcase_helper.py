"""Tests for :mod:`src.helpers.showcase`."""

from __future__ import annotations

from src.helpers.showcase import get_pinned_achievements, get_pinned_games


def test_pinned_games_are_the_users_own_with_progress(
    make_user, make_pinned_game, db_session
) -> None:
    """A game without reported progress counts as none unlocked."""
    owner = make_user()
    own = make_pinned_game(user=owner)
    make_pinned_game(user=make_user())
    db_session.commit()

    pins = get_pinned_games(owner)

    assert [pin.id for pin in pins] == [own.id]
    assert pins[0].current_achievements == 0


def test_locked_achievement_keeps_its_secret(
    make_user, make_pinned_achievement, db_session
) -> None:
    """Pinning an achievement that is not unlocked does not reveal it."""
    owner = make_user()
    pin = make_pinned_achievement(user=owner)
    db_session.commit()

    (shown,) = get_pinned_achievements(owner)

    assert shown.id == pin.id
    assert shown.description == pin.achievement.description_when_locked
