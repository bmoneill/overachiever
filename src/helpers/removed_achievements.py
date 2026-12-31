"""Handling of achievements that a platform no longer lists.

They are flagged rather than deleted.  Players who unlocked one keep it, but
it is not shown to anyone else or counted as something left to unlock.
"""

from __future__ import annotations

from typing import Any, Iterable

from ..models import db
from ..models.achievement import Achievement
from ..models.user_achievement import UserAchievement


def flag_removed(
    achievements: Iterable[Achievement], listed_ids: set[str]
) -> None:
    """Flag the achievements that are not listed, and unflag those that are.

    :param achievements: The saved achievements of one title.
    :param listed_ids: The platform IDs in a complete list of the title's
        achievements.
    """
    for achievement in achievements:
        removed = achievement.achievement_id not in listed_ids
        if bool(achievement.removed) != removed:
            achievement.removed = removed


def is_listed() -> Any:
    """Return the SQL condition for achievements the platform still lists."""
    return Achievement.removed.is_(False)


def is_listed_for(user_id: int) -> Any:
    """Return the SQL condition for achievements that count for a player.

    These are the listed ones, and those the player unlocked before they were
    removed.

    :param user_id: The player.
    """
    unlocked = db.select(UserAchievement.achievement_id).where(
        UserAchievement.user_id == user_id
    )
    return db.or_(is_listed(), Achievement.id.in_(unlocked))
