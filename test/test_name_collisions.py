"""Tests for :mod:`src.helpers.name_collisions` and logging in despite them."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from flask import Flask

from src import db
from src.helpers.account_lookup import find_all_by_email, find_by_username

_INSERT = (
    "INSERT INTO users (id, username, email, password_hash, email_verified)"
    " VALUES (?, ?, ?, 'x', 1)"
)


def _start(path: Path) -> Flask:
    """Start an app on the database, as each worker does."""
    app = Flask(__name__)
    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{path}"
    db.init_app(app)
    return app


@pytest.fixture()
def path(tmp_path: Path) -> Path:
    """A database made before names had to differ in more than case."""
    path = tmp_path / "old.db"
    _start(path)
    with sqlite3.connect(path) as conn:
        conn.execute("DROP INDEX uq_users_username_nocase")
        conn.execute("DROP INDEX uq_users_email_nocase")
    return path


def test_indexes_are_added(path: Path) -> None:
    """The database then refuses names that only differ in case."""
    _start(path)
    _start(path)

    with sqlite3.connect(path) as conn:
        conn.execute(_INSERT, (1, "Ben", "ben@example.com"))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(_INSERT, (2, "ben", "other@example.com"))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(_INSERT, (3, "other", "BEN@example.com"))


def test_collisions_are_reported(
    path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """The site starts, keeps all users, and names those to look at."""
    with sqlite3.connect(path) as conn:
        conn.execute(_INSERT, (5, "Ben", "ben@example.com"))
        conn.execute(_INSERT, (7, "ben", "Victim@example.com"))
        conn.execute(_INSERT, (6, "BEN", "victim@example.com"))
        conn.execute(_INSERT, (8, "ann", "ann@example.com"))

    app = _start(path)

    assert "IDs 5, 6, 7 have the same username" in caplog.text
    assert "IDs 6, 7 have the same email" in caplog.text
    # Logs are kept for a while and may be passed on.
    assert "example.com" not in caplog.text
    with app.app_context():
        assert find_by_username("ben").id == 7
        assert find_by_username("Ben").id == 5
        assert find_by_username("bEn") is None
        assert find_by_username("ANN").id == 8
        found = find_all_by_email("VICTIM@example.com")
        assert {user.id for user in found} == {6, 7}


def test_index_is_added_once_collisions_are_resolved(path: Path) -> None:
    """Collisions of one column do not affect the other."""
    with sqlite3.connect(path) as conn:
        conn.execute(_INSERT, (1, "Ben", "a@example.com"))
        conn.execute(_INSERT, (2, "ben", "b@example.com"))

    def indexes() -> set[str]:
        """Start the app and return the names of the new indexes."""
        _start(path)
        with sqlite3.connect(path) as conn:
            rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE name LIKE '%_nocase'"
            )
            return {name for (name,) in rows}

    assert indexes() == {"uq_users_email_nocase"}
    with sqlite3.connect(path) as conn:
        conn.execute("UPDATE users SET username = 'ben2' WHERE id = 2")
    assert indexes() == {"uq_users_email_nocase", "uq_users_username_nocase"}


def test_other_letters_are_compared_exactly(path: Path) -> None:
    """SQLite only knows the case of ASCII letters, which does no harm."""
    with sqlite3.connect(path) as conn:
        conn.execute(_INSERT, (1, "a", "é@example.com"))
        conn.execute(_INSERT, (2, "b", "É@example.com"))

    app = _start(path)

    with app.app_context():
        assert [u.id for u in find_all_by_email("é@Example.com")] == [1]
