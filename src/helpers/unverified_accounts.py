"""
Expiry of accounts whose email address was never verified.

Anyone can sign up with the address of someone else.  Such an account must not
reserve the address and its username forever, so it makes way for a new one
once its verification link has expired.  Until then, the owner of the address
can take the account over by resetting its password.
"""

from __future__ import annotations

from ..models import db
from ..models.account_token import AccountToken
from ..models.email_verification_token import EmailVerificationToken
from ..models.user import User
from . import account_deletion
from .clock import utc_now
from .transactions import lock_database


def _has_valid_token(user_id: int) -> bool:
    """Return whether the user has a link that would verify their address."""
    now = utc_now()
    return any(
        model.query.filter(
            model.user_id == user_id, model.expires_at > now
        ).first()
        for model in (EmailVerificationToken, AccountToken)
    )


def _is_unused(user: User) -> bool:
    """
    Return whether deleting an account loses nothing.

    Unverified users cannot log in, but accounts older than this rule may
    contain something.
    """
    return not (
        user.bio
        or user.xuid
        or user.steam_id
        or user.psn_id
        or account_deletion.owns_rows(user.id)
    )


def release_expired(
    username: str | None = None, email: str | None = None
) -> None:
    """
    Delete expired accounts that have this username or email address.

    The caller is responsible for committing.

    :param username: A username that somebody wants to use.
    :param email: An email address that somebody wants to use.
    """
    # Otherwise the account could be verified right after this check.
    lock_database()
    users = User.query.filter(
        User.email_verified.is_(False),
        db.or_(
            User.username.collate("NOCASE") == username,
            User.email.collate("NOCASE") == email,
        ),
    ).all()
    for user in users:
        if not _has_valid_token(user.id) and _is_unused(user):
            # Unused accounts have no pictures that would have to be removed.
            account_deletion.delete_account(user.id)
