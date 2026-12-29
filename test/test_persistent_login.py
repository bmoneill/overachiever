"""Tests for "Remember me" on the login page."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from flask import Flask, g
from flask.testing import FlaskClient
from werkzeug.security import generate_password_hash

from src import app as src_app
from src.helpers import persistent_login
from src.models.user import User


@pytest.fixture()
def verified_user(db_session, make_user) -> User:
    """A user who can log in with the password ``testpass``."""
    user = make_user(
        username="player",
        password_hash=generate_password_hash("testpass"),
        email_verified=True,
    )
    db_session.commit()
    return user


def _log_in(client: FlaskClient, **fields: str) -> None:
    """Log in as the test user, with extra form fields."""
    response = client.post(
        "/login",
        data={"username": "player", "password": "testpass", **fields},
    )
    assert response.status_code == 302


def _log_out(client: FlaskClient) -> None:
    """Submit the form in the navigation bar."""
    g.pop("_login_user", None)
    g.pop("csrf_token", None)
    page = client.get("/settings").text
    token = page.split('name="csrf_token" value="')[1].split('"')[0]
    client.post("/logout", data={"csrf_token": token})


def _is_logged_in(client: FlaskClient) -> bool:
    """Return whether a page that needs a login can be opened."""
    # Flask-Login caches the user in ``g``, which the requests of a test share.
    g.pop("_login_user", None)
    return client.get("/settings").status_code == 200


def _close_browser(client: FlaskClient) -> None:
    """Drop the session cookie, as closing the browser does."""
    client.delete_cookie("session")


def test_application_protects_remember_cookie() -> None:
    """The real application keeps the cookie from scripts and plain HTTP."""
    assert src_app.config["REMEMBER_COOKIE_DURATION"] == timedelta(days=30)
    assert src_app.config["REMEMBER_COOKIE_HTTPONLY"] is True
    assert src_app.config["REMEMBER_COOKIE_SAMESITE"] == "Lax"
    assert (
        src_app.config["REMEMBER_COOKIE_SECURE"]
        == src_app.config["SESSION_COOKIE_SECURE"]
    )


@pytest.mark.parametrize("secure", [True, False])
def test_remember_cookie_follows_session_cookie(secure: bool) -> None:
    """Both cookies need HTTPS, or neither does."""
    app = Flask(__name__)
    app.config["SESSION_COOKIE_SECURE"] = secure
    persistent_login.init_app(app)
    assert app.config["REMEMBER_COOKIE_SECURE"] is secure


def test_login_page_offers_unticked_box(client: FlaskClient) -> None:
    """The user has to opt in."""
    page = client.get("/login").get_data(as_text=True)
    assert '<input type="checkbox" name="remember" />' in page
    assert "Remember me for 30 days" in page


def test_without_remember_me_login_ends_with_browser(
    client: FlaskClient, verified_user: User
) -> None:
    """No persistent cookie is set unless the box is ticked."""
    _log_in(client)
    assert client.get_cookie("remember_token") is None
    assert _is_logged_in(client)

    _close_browser(client)
    assert not _is_logged_in(client)


def test_remember_me_survives_closing_the_browser(
    client: FlaskClient, verified_user: User
) -> None:
    """The remember cookie logs the user in again."""
    _log_in(client, remember="on")
    cookie = client.get_cookie("remember_token")
    assert cookie is not None and cookie.expires is not None
    lifetime = cookie.expires - datetime.now(timezone.utc)
    assert timedelta(days=29) < lifetime <= timedelta(days=30)

    _close_browser(client)
    assert _is_logged_in(client)


def test_logout_removes_remember_cookie(
    client: FlaskClient, verified_user: User
) -> None:
    """Logging out also ends the persistent login."""
    _log_in(client, remember="on")
    _log_out(client)

    assert client.get_cookie("remember_token") is None
    assert not _is_logged_in(client)


def _copied_client(client: FlaskClient, app: Flask) -> FlaskClient:
    """Return another browser holding a copy of the remember cookie."""
    cookie = client.get_cookie("remember_token")
    assert cookie is not None
    other = app.test_client()
    other.set_cookie("remember_token", cookie.value)
    return other


def test_logout_revokes_copied_cookies(
    client: FlaskClient, route_app: Flask, verified_user: User
) -> None:
    """A copy of the cookie stops working on logout."""
    _log_in(client, remember="on")
    thief = _copied_client(client, route_app)
    assert _is_logged_in(thief)

    _log_out(client)

    thief.delete_cookie("session")
    assert not _is_logged_in(thief)


def test_logout_keeps_other_devices_logged_in(
    client: FlaskClient, route_app: Flask, verified_user: User
) -> None:
    """Each login is revoked on its own."""
    other = route_app.test_client()
    _log_in(client, remember="on")
    g.pop("_login_user", None)
    _log_in(other, remember="on")

    _log_out(client)

    assert _is_logged_in(other)


def test_log_out_everywhere(
    client: FlaskClient, route_app: Flask, verified_user: User
) -> None:
    """All logins of the user end, with and without "Remember me"."""
    other = route_app.test_client()
    _log_in(client, remember="on")
    g.pop("_login_user", None)
    _log_in(other)
    g.pop("_login_user", None)
    page = client.get("/settings").get_data(as_text=True)
    token = page.split('name="csrf_token" value="')[-1].split('"')[0]

    g.pop("_login_user", None)
    response = client.post("/logout-everywhere", data={"csrf_token": token})

    assert response.location == "/login"
    assert client.get_cookie("remember_token") is None
    assert not _is_logged_in(client)
    assert not _is_logged_in(other)


def test_log_out_everywhere_needs_csrf_token(
    client: FlaskClient, verified_user: User
) -> None:
    """A forged form changes nothing."""
    _log_in(client)
    g.pop("_login_user", None)
    client.post("/logout-everywhere")

    assert _is_logged_in(client)
