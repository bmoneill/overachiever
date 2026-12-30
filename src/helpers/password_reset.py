"""Sending of links that let users choose a new password."""

from __future__ import annotations

from flask import current_app

from ..models import db
from ..models.user import User
from . import account_tokens
from .account_emails import send_password_reset_email
from .account_lookup import find_all_by_email
from .email import reserve_email
from .share import public_url
from .transactions import lock_database


def _create_token(user_id: int, email: str) -> str | None:
    """
    Save a new token for a user, unless they were deleted or changed.

    :param user_id: The user whose password is to be reset.
    :param email: The email address the user is known to have.
    """
    lock_database()
    if User.query.filter_by(id=user_id, email=email).count() == 0:
        db.session.rollback()
        return None
    token = account_tokens.create(user_id, account_tokens.PASSWORD_RESET, email)
    db.session.commit()
    return token


def send_reset_links(email: str) -> None:
    """
    Email a link to every account with this address.

    There is no result, because the person who asked for the link must not learn
    whether there is such an account.  Unverified accounts are included.  This
    way, the owner of the address can take them over if somebody else has signed
    up with it.

    :param email: The address as entered.  Emails go to the stored address.
    """
    accounts = [
        (user.id, user.username, user.email)
        for user in find_all_by_email(email)
    ]
    for user_id, username, address in accounts:
        # Checked first, because a new token makes the previous email useless.
        if not reserve_email(address):
            current_app.logger.warning(
                "No password reset email for user %s: too many emails", user_id
            )
            continue
        token = _create_token(user_id, address)
        if token is not None:
            send_password_reset_email(
                address, username, public_url("reset_password", token=token)
            )
