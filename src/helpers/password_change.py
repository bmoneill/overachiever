"""Changes of passwords, and what has to happen together with them."""

from __future__ import annotations

from ..models import db
from ..models.user import User
from . import account_tokens, login_sessions
from .account_deletion import abort_if_deleted


def is_password_current(user: User) -> bool:
    """
    Return whether the password hash of ``user`` is still the stored one.

    Checking a password takes a moment, in which another request can change it.
    Call this before saving anything that the old password must not allow.  The
    database stays locked until the commit, so the answer remains true.  It has
    the same requirements as :func:`~.account_deletion.abort_if_deleted`.

    :param user: The user as loaded before the password was checked.
    """
    abort_if_deleted(user.id)
    stored = db.session.query(User.password_hash).filter_by(id=user.id)
    return stored.scalar() == user.password_hash


def change_password(
    user: User, password_hash: str, keep_login: str | None = None
) -> None:
    """
    Set a new password and end what the old one allowed.

    The caller is responsible for committing.

    :param user: The user whose password it is.
    :param password_hash: Hash of the new password.
    :param keep_login: Token of a login that does not end.
    """
    user.password_hash = password_hash
    login_sessions.revoke_all(user.id, keep=keep_login)
    account_tokens.revoke_all(user.id)
