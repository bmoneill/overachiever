"""The games, achievements and pins that a user has on one platform."""

from __future__ import annotations

from sqlalchemy import func

from ..api.achievement_api import AchievementAPIError
from ..models import db
from ..models.achievement import Achievement
from ..models.pinned_achievement import PinnedAchievement
from ..models.pinned_game import PinnedGame
from ..models.title import Title
from ..models.user import User
from ..models.user_achievement import UserAchievement
from ..models.user_title import UserTitle
from .account_deletion import abort_if_deleted
from .platform import ACCOUNT_COLUMNS
from .transactions import lock_database


def count_achievements(user_id: int) -> int:
    """Return how many achievements a user has in all of their games."""
    return (
        UserTitle.query.filter_by(user_id=user_id)
        .with_entities(
            func.coalesce(func.sum(UserTitle.current_achievements), 0)
        )
        .scalar()
    )


def delete_platform_data(user_id: int, platform: int) -> None:
    """
    Delete what a user has on a platform, and count their achievements again.

    The same games on other platforms are kept, even if they are combined.  So
    are the games and achievements themselves, since all players share them.

    The caller has locked the database, and commits.

    :param user_id: The owner of the data.
    :param platform: The platform whose data is deleted.
    """
    titles = db.select(Title.id).where(Title.platform == platform)
    achievements = db.select(Achievement.id).where(
        Achievement.title_id.in_(titles)
    )
    for column, ids in (
        (UserAchievement.achievement_id, achievements),
        (PinnedAchievement.achievement_id, achievements),
        (UserTitle.title_id, titles),
        (PinnedGame.title_id, titles),
    ):
        model = column.class_
        model.query.filter(model.user_id == user_id, column.in_(ids)).delete()
    User.query.filter_by(id=user_id).update(
        {"achievement_count": count_achievements(user_id)}
    )


def platforms_with_games(user_id: int) -> set[int]:
    """Return the platforms that a user has games on."""
    rows = (
        Title.query.join(UserTitle, UserTitle.title_id == Title.id)
        .filter(UserTitle.user_id == user_id)
        .with_entities(Title.platform)
        .distinct()
    )
    return {platform for (platform,) in rows}


def abort_if_unlinked(user_id: int, platform: int, account_id: str) -> None:
    """
    Discard all changes if a user no longer has a platform account linked.

    Call this before saving what a platform reported about the account.  It may
    have been unlinked since, and its data deleted.  Otherwise this is like
    :func:`~.account_deletion.abort_if_deleted`, which it includes.

    :param user_id: The user that the changes refer to.
    :param platform: The platform that was asked.
    :param account_id: The account that it was asked about.
    :raises AchievementAPIError: If the account is not linked anymore.
    """
    with db.session.no_autoflush:
        lock_database()
        linked = (
            User.query.filter_by(id=user_id)
            .with_entities(getattr(User, ACCOUNT_COLUMNS[platform]))
            .scalar()
        )
    if linked == account_id:
        return
    abort_if_deleted(user_id)
    db.session.rollback()
    raise AchievementAPIError("The account is no longer linked.")
