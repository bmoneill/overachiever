"""Logging in, once the user has proven who they are."""

from __future__ import annotations

from flask_login import login_user

from ..models import db
from ..models.user import User
from . import login_sessions
from .password_change import is_password_current


def log_in(user: User, remember: bool = False) -> bool:
    """
    Log a user in on this browser and commit all changes.

    :param user: The user, whose password has been checked.
    :param remember: Whether the login outlasts closing the browser.
    :return: ``False`` if the password was changed meanwhile.
    """
    if not is_password_current(user):
        db.session.rollback()
        return False
    user.login_token = login_sessions.create(user.id)
    db.session.commit()
    login_user(user, remember=remember)
    return True
