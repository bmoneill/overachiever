"""
Initializes the database.
"""

import os

from sqlalchemy import Connection, inspect, update
from sqlalchemy.pool import StaticPool
from sqlalchemy.schema import CreateIndex

from .helpers.time_format import EARLIEST_REAL_UNLOCK
from .helpers.name_collisions import enforce_unique_names
from .models import db
from .models.title import COMBINED_INTO_INDEX
from .models.user import PSN_ID_INDEX
from .models.user_achievement import UserAchievement

_APP_DIR = os.path.dirname(os.path.abspath(__file__))

DATABASE = os.environ.get(
    "DATABASE",
    os.path.join(_APP_DIR, "..", "overachiever.db"),
)


# Columns of ``titles`` that databases may have been made without.
_NEW_TITLE_COLUMNS: dict[str, str] = {
    "combined_into_id": "INTEGER REFERENCES titles (id)",
    "matched_manually": "BOOLEAN NOT NULL DEFAULT 0",
    "no_achievements": "BOOLEAN NOT NULL DEFAULT 0",
}


# The same for ``users``.
_NEW_USER_COLUMNS: dict[str, str] = {
    "terms_accepted_at": "DATETIME",
    "terms_version": "VARCHAR",
    "avatar_platform": "INTEGER",
}


# And for both tables of pinned items.
_NEW_PIN_COLUMNS: dict[str, str] = {
    "position": "INTEGER",
}


# And for ``achievements``.
_NEW_ACHIEVEMENT_COLUMNS: dict[str, str] = {
    "removed": "BOOLEAN NOT NULL DEFAULT 0",
}


def _add_columns(
    connection: Connection, table: str, columns: dict[str, str]
) -> None:
    """Add columns to ``table`` that did not exist when it was created."""
    existing = {c["name"] for c in inspect(connection).get_columns(table)}
    for name, definition in columns.items():
        if name not in existing:
            connection.exec_driver_sql(
                f"ALTER TABLE {table} ADD COLUMN {name} {definition}"
            )


def _clear_placeholder_times(connection: Connection) -> None:
    """Remove dates such as 0001-01-01, which used to be saved as unlock times.

    Syncs save them as unknown now, see ``known_unlock_time``.
    """
    connection.execute(
        update(UserAchievement)
        .where(UserAchievement.time_unlocked < EARLIEST_REAL_UNLOCK)
        .values(time_unlocked=None)
    )


def init_app(app):
    """Configure SQLAlchemy on the Flask application and create tables."""
    app.config.setdefault(
        "SQLALCHEMY_DATABASE_URI",
        f"sqlite:///{os.path.abspath(DATABASE)}",
    )
    app.config.setdefault("SQLALCHEMY_TRACK_MODIFICATIONS", False)

    db.init_app(app)

    with app.app_context(), db.engine.connect() as connection:
        # Worker processes start at the same time.  The lock makes them wait
        # for each other, so that they do not try to create the same tables.
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        db.metadata.create_all(connection)
        # create_all() does not add new columns or indexes to tables that
        # already exist.
        _add_columns(connection, "titles", _NEW_TITLE_COLUMNS)
        _add_columns(connection, "users", _NEW_USER_COLUMNS)
        _add_columns(connection, "achievements", _NEW_ACHIEVEMENT_COLUMNS)
        _add_columns(connection, "pinned_games", _NEW_PIN_COLUMNS)
        _add_columns(connection, "pinned_achievements", _NEW_PIN_COLUMNS)
        connection.execute(CreateIndex(COMBINED_INTO_INDEX, if_not_exists=True))
        connection.execute(CreateIndex(PSN_ID_INDEX, if_not_exists=True))
        _clear_placeholder_times(connection)
        enforce_unique_names(connection)
        connection.commit()

    # With "gunicorn --preload" this runs before the workers are forked.  SQLite
    # connections must not be used by several processes, so none may be left
    # open for them to inherit.  An in-memory database only exists as long as
    # its single connection, which StaticPool holds, so that one is kept.
    with app.app_context():
        if not isinstance(db.engine.pool, StaticPool):
            db.engine.dispose()
