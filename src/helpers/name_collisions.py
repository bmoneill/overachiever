"""
Unique usernames and email addresses, regardless of case.

Databases made before this was enforced can contain accounts that only differ
in case.  Which of them to rename or delete is up to the operator, so they are
reported in the log and left alone.  Until then the database does not enforce
the rule, but :func:`src.helpers.registration.create_user` still does.
"""

from __future__ import annotations

import logging

from sqlalchemy import Connection, func, select
from sqlalchemy.schema import CreateIndex

from ..models.user import EMAIL_INDEX, USERNAME_INDEX, User

log = logging.getLogger(__name__)

_INDEXES = {"username": USERNAME_INDEX, "email": EMAIL_INDEX}


def find_collisions(connection: Connection, column: str) -> list[list[int]]:
    """
    Return groups of user IDs whose values only differ in case.

    :param connection: Connection to the database.
    :param column: Name of a text column of :class:`~src.models.user.User`.
    """
    value = getattr(User, column).collate("NOCASE")
    groups = connection.execute(
        select(func.group_concat(User.id))
        .group_by(value)
        .having(func.min(User.id) < func.max(User.id))
        .order_by(func.min(User.id))
    ).scalars()
    return [sorted(map(int, group.split(","))) for group in groups]


def enforce_unique_names(connection: Connection) -> None:
    """
    Add the unique indexes to an existing database, unless rows prevent it.

    :param connection: Connection to the database, which must be locked.
    """
    for column, index in _INDEXES.items():
        collisions = find_collisions(connection, column)
        for user_ids in collisions:
            log.warning(
                "The accounts with the IDs %s have the same %s, except for "
                "upper and lower case. See 'Duplicate accounts' in "
                "doc/DEPLOYING.md.",
                ", ".join(map(str, user_ids)),
                column,
            )
        if not collisions:
            connection.execute(CreateIndex(index, if_not_exists=True))
