"""Deletion of user accounts and everything that belongs to them."""

from __future__ import annotations

from flask import abort

from ..models import db
from ..models.email_verification_token import EmailVerificationToken
from ..models.guide import Guide
from ..models.guide_rating import GuideRating
from ..models.guide_report import GuideReport
from ..models.login_session import LoginSession
from ..models.pinned_achievement import PinnedAchievement
from ..models.pinned_game import PinnedGame
from ..models.platform_profile import PlatformProfile
from ..models.user import User
from ..models.user_achievement import UserAchievement
from ..models.user_follow import UserFollow
from ..models.user_title import UserTitle
from . import profile_fetches
from .transactions import lock_database

# Models whose rows belong to the user in their ``user_id`` column.  SQLite does
# not enforce foreign keys here, so a model missing from this list would leave
# its rows behind.
_OWNED_MODELS: tuple[type[db.Model], ...] = (
    EmailVerificationToken,
    GuideRating,
    GuideReport,
    LoginSession,
    PinnedAchievement,
    PinnedGame,
    PlatformProfile,
    UserAchievement,
    UserTitle,
)


def delete_account(user_id: int) -> list[str]:
    """
    Delete a user and their data, and end all of their logins.

    Guides stay available to others, but no longer name their author.  Games
    and achievements stay too, since all players share them.

    The caller is responsible for committing.

    :param user_id: The user to delete.
    :return: The URLs of their platform pictures, to pass to
        :func:`~.avatar_files.remove_unused` after committing.
    """
    # Otherwise a picture that is saved right after this looks for them would
    # be left behind.
    lock_database()
    avatar_urls: list[str] = []
    for profile in PlatformProfile.query.filter_by(user_id=user_id):
        avatar_urls.append(profile.avatar_url)
        avatar_urls.append(
            profile_fetches.forget(profile.platform, profile.account_id)
        )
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
    return avatar_urls


def abort_if_deleted(*user_ids: int) -> None:
    """
    Discard all changes and answer with a 404 if a user no longer exists.

    Call this before saving anything that refers to a user, since the account
    may have been deleted after the request loaded it.  The database stays
    locked until the commit, so nobody can delete the account after the check.

    The changes must not have been flushed yet.  They can include rows that
    were deleted together with the user, and updating those is an error.

    :param user_ids: All users that the changes refer to.
    """
    with db.session.no_autoflush:
        lock_database()
        existing = User.query.filter(User.id.in_(user_ids)).count()
    if existing < len(set(user_ids)):
        db.session.rollback()
        abort(404, "This account has been deleted.")
