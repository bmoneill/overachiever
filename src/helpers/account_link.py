"""Linking of platform accounts to users who have proven to own them."""

from __future__ import annotations

from typing import Literal

from ..models import db
from ..models.user import User
from .account_deletion import abort_if_deleted
from .avatar_files import remove_unused
from .platform import ACCOUNT_COLUMNS
from .platform_data import delete_platform_data
from .platform_profiles import delete_profile
from .transactions import lock_database


def claim_account(
    user: User, column: Literal["xuid", "steam_id", "psn_id"], account_id: str
) -> None:
    """
    Link a platform account to ``user`` and unlink it from anyone else.

    Only call this once ``user`` has proven to own the account.  Another user
    who has it linked cannot have done so, or has since given it up.  They
    lose what was synced from it.

    ``user`` loses what they have from any other account of that platform.
    Unlinking an account used to keep it.

    :param user: The owner of the platform account.
    :param column: The :class:`User` column that identifies the account.
    :param account_id: The platform's ID of the account.
    """
    abort_if_deleted(user.id)
    platform = next(p for p, c in ACCOUNT_COLUMNS.items() if c == column)
    linked = getattr(User, column)
    others = User.query.filter(linked == account_id, User.id != user.id)
    for (other_id,) in others.with_entities(User.id).all():
        delete_platform_data(other_id, platform)
    # Not by looking at ``user``, since another request may have linked an
    # account after it was loaded.
    if (
        User.query.filter_by(id=user.id).with_entities(linked).scalar()
        != account_id
    ):
        delete_platform_data(user.id, platform)
    # Their profile picture must not come back if they link another account.
    others.filter(User.avatar_platform == platform).update(
        {"avatar_platform": None}
    )
    others.update({column: None})
    User.query.filter_by(id=user.id).update({column: account_id})
    db.session.commit()


def unlink_account(user: User, platform: int) -> None:
    """
    Unlink a platform account, and delete everything that came from it.

    Without a linked account, this deletes what is left of an earlier one.

    :param user: The user who has the account linked.
    :param platform: The platform of the account.
    """
    # A sync that is running now saves nothing anymore, since it looks for the
    # account once it has locked the database itself.
    lock_database()
    User.query.filter_by(id=user.id).update({ACCOUNT_COLUMNS[platform]: None})
    avatar_url = delete_profile(user, platform)
    delete_platform_data(user.id, platform)
    db.session.commit()
    remove_unused([avatar_url])
