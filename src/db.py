"""
Initializes the database.
"""

import os

from sqlalchemy import Connection, inspect
from sqlalchemy.schema import CreateIndex

from .models import db
from .models.title import COMBINED_INTO_INDEX
from .models.user import PSN_ID_INDEX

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


def _add_title_columns(connection: Connection) -> None:
    """Add columns to ``titles`` that did not exist when it was created."""
    existing = {c["name"] for c in inspect(connection).get_columns("titles")}
    for name, definition in _NEW_TITLE_COLUMNS.items():
        if name not in existing:
            connection.exec_driver_sql(
                f"ALTER TABLE titles ADD COLUMN {name} {definition}"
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
        _add_title_columns(connection)
        connection.execute(CreateIndex(COMBINED_INTO_INDEX, if_not_exists=True))
        connection.execute(CreateIndex(PSN_ID_INDEX, if_not_exists=True))
        connection.commit()
