"""Tests for :mod:`src.api.response_cache`."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from flask import Flask
from http_fakes import make_response
from sqlalchemy.exc import OperationalError

from src import db as app_db
from src.api import response_cache
from src.api.response_cache import build_cache_key, load, store
from src.models.cached_response import CachedResponse

URL = "https://api.example.com/data"


@pytest.fixture()
def clock(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """Replace the time by one that tests can change."""
    fake = SimpleNamespace(now=1000.0)
    monkeypatch.setattr(
        response_cache, "time", SimpleNamespace(time=lambda: fake.now)
    )
    return fake


class TestBuildCacheKey:
    """Tests for :func:`build_cache_key`."""

    def test_same_request_has_same_key(self) -> None:
        """All workers must find each other's entries."""
        assert build_cache_key(URL, {"a": "1"}) == build_cache_key(
            URL, {"a": "1"}
        )

    def test_different_requests_have_different_keys(self) -> None:
        """Both the URL and the parameters matter."""
        keys = {
            build_cache_key(URL),
            build_cache_key(URL + "2"),
            build_cache_key(URL, {"a": "1"}),
            build_cache_key(URL, {"a": "2"}),
        }
        assert len(keys) == 4

    def test_does_not_reveal_api_keys(self) -> None:
        """Steam's API key is a parameter, and keys are saved."""
        assert "secret" not in build_cache_key(URL, {"key": "secret"})


@pytest.mark.usefixtures("db_session")
class TestLoadAndStore:
    """Tests for :func:`load` and :func:`store`."""

    def test_missing_entry(self) -> None:
        """Requests that were not made yet are not cached."""
        assert load("a") is None

    def test_response_is_restored(self) -> None:
        """The status and the body survive, including non-ASCII text."""
        store("a", make_response(404, {"name": "Pokémon ™"}), 60)
        entry = load("a")
        assert entry is not None and entry.response is not None
        assert entry.response.status_code == 404
        assert entry.response.json() == {"name": "Pokémon ™"}

    def test_failure_without_response(self) -> None:
        """Such a failure differs from an entry that does not exist."""
        store("a", None, 60)
        entry = load("a")
        assert entry is not None and entry.response is None

    def test_entry_is_replaced(self, clock: SimpleNamespace) -> None:
        """Storing again updates the response and when it expires."""
        store("a", None, 60)
        clock.now += 50
        store("a", make_response(200, [1]), 60)
        clock.now += 50
        entry = load("a")
        assert entry is not None and entry.response is not None
        assert entry.response.json() == [1]

    def test_expired_entries_are_dropped(self, clock: SimpleNamespace) -> None:
        """They are not used, and removed when something else is stored."""
        store("a", make_response(), 60)
        clock.now += 60
        assert load("a") is None
        store("b", make_response(), 60)
        assert [row.key for row in CachedResponse.query] == ["b"]

    def test_size_is_limited(
        self, clock: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The oldest entries make room for new ones."""
        monkeypatch.setattr(response_cache, "MAX_CACHE_ENTRIES", 2)
        for key in "abc":
            clock.now += 1
            store(key, make_response(), 60)
        assert {row.key for row in CachedResponse.query} == {"b", "c"}

    def test_locked_database_is_not_an_error(self) -> None:
        """The response can be used even if it cannot be cached."""
        error = OperationalError("", None, Exception("database is locked"))
        with patch.object(response_cache, "insert", side_effect=error):
            store("a", make_response(), 60)
        assert load("a") is None


def _file_app(path: Path) -> Flask:
    """Create an app on a database file, as each worker does."""
    app = Flask(__name__)
    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{path}"
    app_db.init_app(app)
    return app


def test_other_process_finds_the_response(tmp_path: Path) -> None:
    """Regression test: every worker process sent the same request again."""
    path = tmp_path / "test.db"
    code = (
        "from src import app\n"
        "from src.api.response_cache import load\n"
        "with app.app_context():\n"
        "    print(load('a').response.json())\n"
    )
    with _file_app(path).app_context():
        store("a", make_response(200, [1, 2]), 60)

    result = subprocess.run(
        [sys.executable, "-c", code],
        env={**os.environ, "DATABASE": str(path)},
        cwd=Path(__file__).parent.parent,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == "[1, 2]"


def test_no_connection_is_left_for_forked_workers(tmp_path: Path) -> None:
    """With ``gunicorn --preload``, workers would inherit open connections."""
    app = _file_app(tmp_path / "test.db")
    with app.app_context():
        assert app_db.db.engine.pool.checkedin() == 0


@pytest.mark.parametrize("uri", ["sqlite://", "sqlite:///:memory:"])
def test_in_memory_database_keeps_its_tables(uri: str) -> None:
    """Regression test: closing its only connection would delete them."""
    app = Flask(__name__)
    app.config["SQLALCHEMY_DATABASE_URI"] = uri
    app_db.init_app(app)
    with app.app_context():
        assert load("a") is None
