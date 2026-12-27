"""The pinned games and achievements of a user, ready to be displayed."""

from __future__ import annotations

from ..models.pinned_achievement import PinnedAchievement
from ..models.pinned_game import PinnedGame
from ..models.user import User
from ..models.user_achievement import UserAchievement
from ..models.user_title import UserTitle
from .showcase_order import showcase_order


def get_pinned_games(user: User) -> list[PinnedGame]:
    """
    Return a user's pinned games in showcase order.

    Each one has ``current_achievements`` set to the number of achievements
    the user has unlocked in the game.

    :param user: The owner of the showcase.
    """
    pinned_games = (
        PinnedGame.query.filter_by(user_id=user.id)
        .order_by(*showcase_order(PinnedGame))
        .all()
    )

    # Attach current_achievements from UserTitle so templates can use
    # game.current_achievements directly.  total_achievements lives on
    # Title and is accessed via game.title.total_achievements.
    for pin in pinned_games:
        user_title = UserTitle.query.filter_by(
            user_id=user.id, title_id=pin.title_id
        ).first()
        # The progress is None if the platform did not report it.
        pin.current_achievements = (
            user_title and user_title.current_achievements
        ) or 0

    return pinned_games


def get_pinned_achievements(user: User) -> list[PinnedAchievement]:
    """
    Return a user's pinned achievements in showcase order.

    Each one has ``description`` set to the text that may be shown, which
    keeps the secret of an achievement that the user has not unlocked.

    :param user: The owner of the showcase.
    """
    pinned_achievements = (
        PinnedAchievement.query.filter_by(user_id=user.id)
        .order_by(*showcase_order(PinnedAchievement))
        .all()
    )

    # Achievements can be pinned without having been unlocked.
    unlocked_ids = {
        achievement_id
        for (achievement_id,) in UserAchievement.query.with_entities(
            UserAchievement.achievement_id
        ).filter(
            UserAchievement.user_id == user.id,
            UserAchievement.achievement_id.in_(
                [pin.achievement_id for pin in pinned_achievements]
            ),
        )
    }
    for pin in pinned_achievements:
        pin.description = (
            pin.achievement.description
            if pin.achievement_id in unlocked_ids
            else pin.achievement.description_when_locked
        )

    return pinned_achievements
