"""Tests for :mod:`src.db`."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from flask import Flask
from sqlalchemy import event
from sqlalchemy.engine import Engine

from src import db


def test_workers_do_not_create_tables_at_the_same_time(tmp_path: Path) -> None:
    """Regression test: a worker crashed if another one was faster.

    Another worker tries to create a table right after this one has found it
    missing.  It has to wait, which here means that it gives up immediately.
    """
    path = tmp_path / "test.db"
    app = Flask(__name__)
    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{path}"
    errors: list[str] = []

    def other_worker(_conn, _cursor, sql, *_args) -> None:
        if not errors and "CREATE TABLE users" in sql:
            errors.append("")
            try:
                with sqlite3.connect(path, timeout=0) as other:
                    other.execute("CREATE TABLE users (id INTEGER)")
            except sqlite3.OperationalError as exc:
                errors.append(str(exc))

    event.listen(Engine, "before_cursor_execute", other_worker)
    try:
        db.init_app(app)
    finally:
        event.remove(Engine, "before_cursor_execute", other_worker)

    assert errors == ["", "database is locked"]
    with sqlite3.connect(path) as connection:
        tables = connection.execute("SELECT name FROM sqlite_master").fetchall()
    assert ("users",) in tables
    assert ("rate_limit_counters",) in tables


def test_unique_psn_id_added_to_existing_database(tmp_path: Path) -> None:
    """Databases made before the index existed should gain it, repeatedly."""
    path = tmp_path / "old.db"
    uri = f"sqlite:///{path}"

    def start() -> None:
        """Start an app on the database, as each worker does."""
        app = Flask(__name__)
        app.config["SQLALCHEMY_DATABASE_URI"] = uri
        db.init_app(app)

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


def test_combined_into_added_to_existing_database(tmp_path: Path) -> None:
    """Databases made before games could be combined keep their titles."""
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE titles (id INTEGER PRIMARY KEY, name VARCHAR,"
            " platform INTEGER, platform_title_id VARCHAR)"
        )
        conn.execute("INSERT INTO titles VALUES (1, 'Halo', 1, '7')")

    for _ in range(2):
        app = Flask(__name__)
        app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{path}"
        db.init_app(app)

    with sqlite3.connect(path) as conn:
        row = conn.execute(
            "SELECT name, combined_into_id, matched_manually FROM titles"
        )
        assert row.fetchall() == [("Halo", None, 0)]
        indexes = conn.execute("SELECT name FROM sqlite_master").fetchall()
    assert ("ix_titles_combined_into_id",) in indexes


def test_terms_columns_added_to_existing_database(tmp_path: Path) -> None:
    """Databases made before agreement was recorded keep their users."""
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE users (id INTEGER PRIMARY KEY, username VARCHAR,"
            " email VARCHAR, psn_id VARCHAR)"
        )
        conn.execute("INSERT INTO users VALUES (1, 'old', 'a@b.c', NULL)")

    for _ in range(2):
        app = Flask(__name__)
        app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{path}"
        db.init_app(app)

    with sqlite3.connect(path) as conn:
        row = conn.execute(
            "SELECT username, terms_accepted_at, terms_version FROM users"
        ).fetchone()
    assert row == ("old", None, None)


def test_avatar_column_added_to_existing_database(tmp_path: Path) -> None:
    """Users made before profile pictures have none."""
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE users (id INTEGER PRIMARY KEY, username VARCHAR,"
            " email VARCHAR, psn_id VARCHAR)"
        )
        conn.execute("INSERT INTO users VALUES (1, 'old', 'a@b.c', NULL)")

    app = Flask(__name__)
    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{path}"
    db.init_app(app)

    with sqlite3.connect(path) as conn:
        row = conn.execute(
            "SELECT username, avatar_platform FROM users"
        ).fetchone()
    assert row == ("old", None)


def test_made_up_unlock_times_are_removed(tmp_path: Path) -> None:
    """Such dates were saved before, and every other date is kept."""
    path = tmp_path / "old.db"

    def start() -> None:
        """Start an app on the database, as each worker does."""
        app = Flask(__name__)
        app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{path}"
        db.init_app(app)

    start()
    times = [
        "0001-01-01T00:00:00.0000000Z",
        "2024-06-01T00:00:00Z",
        None,
        "1970-01-01T00:00:01+00:00",
        "2008-01-01T00:00:00+00:00",
    ]
    with sqlite3.connect(path) as conn:
        conn.executemany(
            "INSERT INTO user_achievements (user_id, achievement_id,"
            " time_unlocked) VALUES (1, ?, ?)",
            enumerate(times),
        )

    start()
    start()

    with sqlite3.connect(path) as conn:
        rows = conn.execute(
            "SELECT time_unlocked FROM user_achievements"
            " ORDER BY achievement_id"
        ).fetchall()
    assert [time for (time,) in rows] == [None, times[1], None, None, times[4]]


def test_removed_column_added_to_existing_database(tmp_path: Path) -> None:
    """Achievements of older databases count as still listed."""
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as connection:
        connection.execute(
            "CREATE TABLE achievements (id INTEGER PRIMARY KEY,"
            " achievement_id VARCHAR NOT NULL, title_id INTEGER NOT NULL,"
            " achievement_name VARCHAR NOT NULL, description TEXT,"
            " locked_description TEXT, gamerscore INTEGER, rarity FLOAT,"
            " image_url VARCHAR)"
        )
        connection.execute(
            "INSERT INTO achievements (achievement_id, title_id,"
            " achievement_name) VALUES ('a', 1, 'A')"
        )
    app = Flask(__name__)
    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{path}"

    db.init_app(app)

    with sqlite3.connect(path) as connection:
        rows = connection.execute("SELECT removed FROM achievements").fetchall()
    assert rows == [(0,)]
