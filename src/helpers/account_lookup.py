"""
Search for accounts by username or email address, ignoring case.

Accounts made before names had to differ in more than case may share one, such
as ``Ben`` and ``ben``.  Their owners can still log in, by writing the name as
they did when they signed up.
"""

from __future__ import annotations

from ..models import db
from ..models.user import User
from .email_address import normalize_email


def find_by_username(username: str) -> User | None:
    """
    Return the user with this name, preferring one with the same case.

    :param username: The name as entered by the user.
    :return: The user, or ``None`` if there is none, or several of whom none
        has the same case.
    """
    users = User.query.filter(User.username.collate("NOCASE") == username).all()
    for user in users:
        if user.username == username:
            return user
    return users[0] if len(users) == 1 else None


def find_all_by_email(email: str) -> list[User]:
    """
    Return all users with this address, which can be several older ones.

    :param email: The address as entered by the user.
    """
    # Older addresses may not be in the form that new ones are stored in.
    spellings = {email, normalize_email(email) or email}
    return User.query.filter(User.email.collate("NOCASE").in_(spellings)).all()


def is_taken(
    username: str | None = None,
    email: str | None = None,
    except_id: int | None = None,
) -> bool:
    """
    Return whether an account has this username or this email address.

    :param username: The username to look for, if any.
    :param email: The email address to look for, if any.
    :param except_id: ID of a user who may have them.
    """
    query = User.query.filter(
        db.or_(
            User.username.collate("NOCASE") == username,
            User.email.collate("NOCASE") == email,
        )
    )
    if except_id is not None:
        query = query.filter(User.id != except_id)
    return query.first() is not None
