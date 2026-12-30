"""Creation of accounts, by users themselves or by the operator."""

from __future__ import annotations

from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash

from ..models import db
from ..models.user import User
from .account_lookup import is_taken
from .email_address import EMAIL_RULES, normalize_email
from .passwords import PASSWORD_RULES, is_valid_password
from .transactions import lock_database
from .unverified_accounts import release_expired
from .usernames import USERNAME_RULES, is_valid_username


class RegistrationError(ValueError):
    """Raised with a message for the user if an account cannot be created."""


def check_details(username: str, email: str, password: str) -> str:
    """
    Check the details of a new account against the rules.

    :return: The email address in the form in which it is stored.
    :raises RegistrationError: If the details are not suitable.
    """
    if not is_valid_username(username):
        raise RegistrationError(USERNAME_RULES)
    normalized = normalize_email(email)
    if normalized is None:
        raise RegistrationError(EMAIL_RULES)
    if not is_valid_password(password):
        raise RegistrationError(PASSWORD_RULES)
    return normalized


def create_user(username: str, email: str, password: str) -> User:
    """
    Add an unverified account whose details :func:`check_details` accepted.

    The database stays locked until the caller commits, so that nobody else can
    take the same name in the meantime.

    :raises RegistrationError: If the username or email address is taken.
    """
    # This takes a moment, so do it before others have to wait.
    password_hash = generate_password_hash(password)
    lock_database()
    release_expired(username, email)
    user = User(
        username=username,
        email=email,
        password_hash=password_hash,
        email_verified=False,
    )
    try:
        taken = is_taken(username, email)
        if not taken:
            db.session.add(user)
            db.session.flush()
    except IntegrityError:
        taken = True
    if taken:
        db.session.rollback()
        raise RegistrationError("Username or email is already taken.")
    return user
