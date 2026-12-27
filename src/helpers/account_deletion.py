"""Deletion of user accounts and everything that belongs to them."""

from __future__ import annotations

from flask import abort

from ..models import db
from ..models.email_verification_token import EmailVerificationToken
from ..models.guide import Guide
from ..models.guide_rating import GuideRating
from ..models.login_session import LoginSession
from ..models.pinned_achievement import PinnedAchievement
from ..models.pinned_game import PinnedGame
from ..models.user import User
from ..models.user_achievement import UserAchievement
from ..models.user_follow import UserFollow
from ..models.user_title import UserTitle

# Models whose rows belong to the user in their ``user_id`` column.  SQLite does
# not enforce foreign keys here, so a model missing from this list would leave
# its rows behind.
_OWNED_MODELS: tuple[type[db.Model], ...] = (
    EmailVerificationToken,
    GuideRating,
    LoginSession,
    PinnedAchievement,
    PinnedGame,
    UserAchievement,
    UserTitle,
)


def delete_account(user_id: int) -> None:
    """
    Delete a user and their data, and end all of their logins.

    Guides stay available to others, but no longer name their author.  Games
    and achievements stay too, since all players share them.

    The caller is responsible for committing.

    :param user_id: The user to delete.
    """
    for model in _OWNED_MODELS:
        model.query.filter_by(user_id=user_id).delete()
    UserFollow.query.filter(
        db.or_(
            UserFollow.follower_id == user_id,
            UserFollow.followed_id == user_id,
        )
    ).delete()
    Guide.query.filter_by(user_id=user_id).update({"user_id": None})
    User.query.filter_by(id=user_id).delete()


def abort_if_deleted(user_id: int) -> None:
    """
    Discard the changes made so far if their user no longer exists.

    Call this right before committing data that took long to fetch, because the
    user may have deleted their account in the meantime.  Nobody else can
    delete it between this check and the commit: writing the changes, which
    happens here, locks the database.

    :param user_id: The user whose data is about to be saved.
    """
    db.session.flush()
    if User.query.filter_by(id=user_id).count() == 0:
        db.session.rollback()
        abort(404, "This account has been deleted.")
