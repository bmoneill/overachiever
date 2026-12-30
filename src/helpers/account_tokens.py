"""
Links for resetting a password or confirming a new email address.

The functions that change something leave committing to the caller.
"""

from __future__ import annotations

import secrets
from datetime import timedelta

from ..models import db
from ..models.account_token import AccountToken
from .clock import utc_now
from .login_sessions import hash_token

PASSWORD_RESET: str = "password_reset"
EMAIL_CHANGE: str = "email_change"

# The emails and pages state that this is one hour.
TOKEN_TTL: timedelta = timedelta(hours=1)


def create(user_id: int, purpose: str, email: str) -> str:
    """
    Return a new token, which replaces previous ones with the same purpose.

    Expired tokens of all users are deleted on the way.

    :param user_id: The user whose account the token is for.
    :param purpose: :data:`PASSWORD_RESET` or :data:`EMAIL_CHANGE`.
    :param email: The address that the token is sent to.
    """
    now = utc_now()
    AccountToken.query.filter(
        db.or_(
            AccountToken.expires_at <= now,
            db.and_(
                AccountToken.user_id == user_id,
                AccountToken.purpose == purpose,
            ),
        )
    ).delete()
    token = secrets.token_urlsafe(32)
    db.session.add(
        AccountToken(
            user_id=user_id,
            purpose=purpose,
            email=email,
            token_hash=hash_token(token),
            expires_at=now + TOKEN_TTL,
        )
    )
    return token


def find(token: str, purpose: str) -> AccountToken | None:
    """
    Return the record of a token that is still valid.

    :param token: The token from the link.
    :param purpose: What the token has to be for.
    """
    return AccountToken.query.filter(
        AccountToken.token_hash == hash_token(token),
        AccountToken.purpose == purpose,
        AccountToken.expires_at > utc_now(),
    ).first()


def consume(record: AccountToken) -> bool:
    """
    Use up a token.

    :param record: A record returned by :func:`find`.
    :return: ``False`` if another request has used or revoked it meanwhile.
    """
    return AccountToken.query.filter_by(id=record.id).delete() == 1


def revoke_all(user_id: int) -> None:
    """
    Make all links that were sent for an account useless.

    :param user_id: The user whose account it is.
    """
    AccountToken.query.filter_by(user_id=user_id).delete()
