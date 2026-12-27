"""Saving of changes that other requests may be making as well."""

from __future__ import annotations

from typing import Any, Callable

from sqlalchemy.exc import IntegrityError

from ..models import db

ATTEMPTS: int = 3


def save(write: Callable[[], None]) -> None:
    """
    Run ``write`` and commit the changes it makes to the session.

    If another request creates the same rows at the same time, ``write`` is
    run again.  It then finds those rows and updates them.

    SQLite allows one writer at a time, so ``write`` must be quick once it has
    changed something.  In particular it must not make network requests.

    :param write: Looks up existing rows, and creates or updates them.
    :raises IntegrityError: If the changes still conflict after some attempts.
    """
    for attempt in range(1, ATTEMPTS + 1):
        try:
            write()
            db.session.commit()
            return
        except IntegrityError:
            db.session.rollback()
            if attempt == ATTEMPTS:
                raise


def lock_database() -> None:
    """Keep others from writing until the session is committed.

    SQLite otherwise only does so from the first change on.  Use this if that
    change depends on rows that others must not change or add in the meantime.
    Rows have to be read again after calling this.
    """
    connection = db.session.connection()
    # A transaction is only open if something was written already, in which
    # case the database is locked.
    if not connection.connection.driver_connection.in_transaction:
        connection.exec_driver_sql("BEGIN IMMEDIATE")


def has_changes() -> bool:
    """Return whether the session contains anything that is not flushed yet."""
    session = db.session
    return bool(session.new or session.dirty or session.deleted)


def update_row(row: db.Model, **values: Any) -> None:
    """Set the columns of ``row`` whose new value is known and different.

    :param row: An instance of any model.
    :param values: The new values.  Columns that are ``None`` are left alone.
    """
    for column, value in values.items():
        if value is not None and getattr(row, column) != value:
            setattr(row, column, value)
