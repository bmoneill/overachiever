"""Tests for :mod:`src.db`."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from flask import Flask

from src.db import init_app


def test_unique_psn_id_added_to_existing_database(tmp_path: Path) -> None:
    """Databases made before the index existed should gain it, repeatedly."""
    path = tmp_path / "old.db"
    uri = f"sqlite:///{path}"

    def start() -> None:
        """Start an app on the database, as each worker does."""
        app = Flask(__name__)
        app.config["SQLALCHEMY_DATABASE_URI"] = uri
        init_app(app)

    start()
    insert = (
        "INSERT INTO users (username, email, password_hash, email_verified,"
        " psn_id) VALUES (?, ?, 'x', 0, ?)"
    )
    with sqlite3.connect(path) as conn:
        conn.execute("DROP INDEX uq_users_psn_id")
        conn.execute(insert, ("a", "a@example.com", "1"))
        conn.execute(insert, ("b", "b@example.com", None))
        conn.execute(insert, ("c", "c@example.com", None))

    start()
    start()

    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT count(*) FROM users").fetchone() == (3,)
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(insert, ("d", "d@example.com", "1"))
