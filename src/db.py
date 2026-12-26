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


def _add_combined_into_column(connection: Connection) -> None:
    """Add ``titles.combined_into_id`` to databases made before it existed."""
    columns = inspect(connection).get_columns("titles")
    if "combined_into_id" not in {column["name"] for column in columns}:
        connection.exec_driver_sql(
            "ALTER TABLE titles ADD COLUMN combined_into_id INTEGER"
            " REFERENCES titles (id)"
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
        _add_combined_into_column(connection)
        connection.execute(CreateIndex(COMBINED_INTO_INDEX, if_not_exists=True))
        connection.execute(CreateIndex(PSN_ID_INDEX, if_not_exists=True))
        connection.commit()
