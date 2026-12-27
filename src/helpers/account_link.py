"""Linking of platform accounts to users who have proven to own them."""

from __future__ import annotations

from typing import Literal

from ..models import db
from ..models.user import User
from .account_deletion import abort_if_deleted


def claim_account(
    user: User, column: Literal["xuid", "steam_id", "psn_id"], account_id: str
) -> None:
    """
    Link a platform account to ``user`` and unlink it from anyone else.

    Only call this once ``user`` has proven to own the account.  Another user
    who has it linked cannot have done so, or has since given it up.

    :param user: The owner of the platform account.
    :param column: The :class:`User` column that identifies the account.
    :param account_id: The platform's ID of the account.
    """
    abort_if_deleted(user.id)
    User.query.filter(
        getattr(User, column) == account_id, User.id != user.id
    ).update({column: None})
    setattr(user, column, account_id)
    db.session.commit()
