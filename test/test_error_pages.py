"""Tests for :mod:`src.helpers.error_pages`."""

from __future__ import annotations

from typing import Iterator
from unittest.mock import patch

import pytest
from flask import Flask, abort
from flask.testing import FlaskClient
from sqlalchemy.exc import OperationalError

from src import app as src_app
from src.helpers import error_pages, platform_icons


@pytest.fixture()
def broken_client(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[FlaskClient]:
    """A client of the real application, which has no working database."""
    monkeypatch.setitem(src_app.config, "PROPAGATE_EXCEPTIONS", False)
    client = src_app.test_client()
    with client.session_transaction() as session:
        session["_user_id"] = "token"
    error = OperationalError("SELECT 1", {}, Exception("no such table"))
    with patch("src.routes._helpers.login_sessions.load", side_effect=error):
        yield client


@pytest.mark.parametrize(
    ("path", "message"),
    [
        ("/no-such-page", "The requested URL was not found"),
        ("/profile/nobody", "There is no player with this name."),
        ("/games/nobody", "There is no player with this name."),
        ("/guides/nintendo/1", "There is no such platform."),
        ("/games/title/999", "This game was not found."),
        ("/games/anyone/xbox/1/guides", "This game was not found."),
        ("/share/nobody/steam/42", "The requested URL was not found"),
    ],
)
def test_not_found_page(client: FlaskClient, path: str, message: str) -> None:
    """The page says what is missing, and still has the navigation."""
    response = client.get(path)

    assert response.status_code == 404
    assert message in response.text
    assert 'id="site-nav"' in response.text


def test_message_is_escaped(client: FlaskClient, route_app: Flask) -> None:
    """Messages are text, not HTML."""
    with patch.dict(
        route_app.view_functions, index=lambda: abort(404, "<b>gone</b>")
    ):
        assert "&lt;b&gt;gone&lt;/b&gt;" in client.get("/").text


def test_messages_are_kept_for_the_next_page(client: FlaskClient) -> None:
    """Browsers can ask for missing files while another page is loading."""
    with client.session_transaction() as session:
        session["_flashes"] = [("success", "Saved!")]

    assert "Saved!" not in client.get("/apple-touch-icon.png").text
    assert "Saved!" in client.get("/login").text


def test_missing_static_file_has_a_plain_page() -> None:
    """There can be many missing images on a page, and nobody sees theirs."""
    response = src_app.test_client().get("/static/img/missing")

    assert response.status_code == 404
    assert "site-nav" not in response.text


def test_not_found_page_without_database(broken_client: FlaskClient) -> None:
    """The plain page is shown if the user of the navigation is gone."""
    response = broken_client.get("/no-such-page")

    assert response.status_code == 404
    assert "site-nav" not in response.text


def test_server_error_page(broken_client: FlaskClient) -> None:
    """The page does not need the database, which may be what has failed."""
    response = broken_client.get("/login")

    assert response.status_code == 500
    assert "Something went wrong" in response.text
    assert "no such table" not in response.text
    assert response.headers["X-Content-Type-Options"] == "nosniff"


@pytest.mark.parametrize("code", [400, 403, 405, 409])
def test_other_errors_are_unchanged(code: int) -> None:
    """Scripts and forms rely on their status."""
    app = Flask("src")
    platform_icons.init_app(app)
    error_pages.init_app(app)
    app.add_url_rule("/", "index", lambda: abort(code))

    response = app.test_client().get("/")

    assert response.status_code == code
    assert "Overachiever" not in response.text
