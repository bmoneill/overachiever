"""
Logins that can be revoked on the server.

The functions that change something leave committing to the caller.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from ..models import db
from ..models.login_session import LoginSession
from ..models.user import User
from .persistent_login import REMEMBER_DAYS


def _utc_now() -> datetime:
    """Return the current UTC time without a time zone, as SQLite stores it."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _hash(token: str) -> str:
    """Return what is stored in place of ``token``."""
    return hashlib.sha256(token.encode()).hexdigest()


def create(user_id: int) -> str:
    """
    Record a new login and return its token.

    Expired logins of all users are deleted on the way.

    :param user_id: The user who is logging in.
    """
    now = _utc_now()
    LoginSession.query.filter(LoginSession.expires_at <= now).delete()
    token = secrets.token_urlsafe(32)
    db.session.add(
        LoginSession(
            user_id=user_id,
            token_hash=_hash(token),
            # Also without "Remember me", a copied cookie must not last.
            expires_at=now + timedelta(days=REMEMBER_DAYS),
        )
    )
    return token


def load(token: str) -> User | None:
    """
    Return the user of a login that is neither revoked nor expired.

    :param token: The token from the cookie.
    """
    user = (
        User.query.join(LoginSession, LoginSession.user_id == User.id)
        .filter(
            LoginSession.token_hash == _hash(token),
            LoginSession.expires_at > _utc_now(),
        )
        .first()
    )
    if user is not None:
        user.login_token = token
    return user


def revoke(token: str) -> None:
    """
    End one login.

    :param token: The token of that login.
    """
    LoginSession.query.filter_by(token_hash=_hash(token)).delete()


def revoke_all(user_id: int) -> None:
    """
    End every login of a user.

    :param user_id: The user to log out everywhere.
    """
    LoginSession.query.filter_by(user_id=user_id).delete()
