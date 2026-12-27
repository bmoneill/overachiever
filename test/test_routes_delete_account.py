"""Tests for :mod:`src.routes.delete_account`."""

from __future__ import annotations

import re

from flask import Flask, g
from flask.testing import FlaskClient
from werkzeug.test import TestResponse

from src.helpers import login_sessions
from src.models.login_session import LoginSession
from src.models.user import User

_URL = "/settings/delete-account"


def _switch_browser() -> None:
    """Forget what was cached in ``g``, which all requests of a test share."""
    g.pop("_login_user", None)
    g.pop("csrf_token", None)


def _token(client: FlaskClient) -> str:
    """Return the CSRF token from the confirmation page."""
    match = re.search(
        r'name="csrf_token" value="([^"]+)"', client.get(_URL).text
    )
    assert match is not None
    return match.group(1)


def _confirm(
    client: FlaskClient, password: str = "testpass", follow: bool = False
) -> TestResponse:
    """Submit the confirmation page with the given password."""
    return client.post(
        _URL,
        data={"csrf_token": _token(client), "password": password},
        follow_redirects=follow,
    )


def _is_logged_in(client: FlaskClient) -> bool:
    """Return whether a page that needs a login can be opened."""
    _switch_browser()
    return client.get("/settings").status_code == 200


class TestConfirmationPage:
    """Tests for ``GET /settings/delete-account``."""

    def test_settings_link_to_it(self, auth_client: FlaskClient) -> None:
        """The settings lead to the warning, and do not delete anything."""
        assert f'href="{_URL}"' in auth_client.get("/settings").text

    def test_warns_before_deleting(self, auth_client: FlaskClient) -> None:
        """Opening the page only asks whether the user is sure."""
        page = auth_client.get(_URL).text

        assert "Are you sure?" in page
        assert "It cannot be undone." in page
        assert "testuser" in page
        assert 'href="/settings"' in page
        assert User.query.count() == 1

    def test_head_request_deletes_nothing(
        self, auth_client: FlaskClient
    ) -> None:
        """Regression test: HEAD, which Flask allows as well, did delete."""
        response = auth_client.head(_URL, data={"password": "testpass"})

        assert response.status_code == 200
        assert User.query.count() == 1

    def test_requires_login(self, client: FlaskClient) -> None:
        """Visitors are sent to the login page."""
        for response in (client.get(_URL), client.post(_URL)):
            assert response.status_code == 302
            assert "/login" in response.headers["Location"]


class TestDeletion:
    """Tests for ``POST /settings/delete-account``."""

    def test_deletes_account(self, auth_client: FlaskClient) -> None:
        """The account is gone and the user is told so."""
        response = _confirm(auth_client, follow=True)

        assert response.request.path == "/login"
        assert "Your account has been deleted." in response.text
        assert User.query.count() == 0
        assert not _is_logged_in(auth_client)

    def test_wrong_password_deletes_nothing(
        self, auth_client: FlaskClient
    ) -> None:
        """Someone at an unlocked computer cannot delete the account."""
        response = _confirm(auth_client, password="wrong", follow=True)

        assert response.request.path == _URL
        assert "Wrong password. Your account was not deleted." in response.text
        assert User.query.count() == 1
        assert _is_logged_in(auth_client)

    def test_missing_password_deletes_nothing(
        self, auth_client: FlaskClient
    ) -> None:
        """The browser requires the password, but that can be bypassed."""
        auth_client.post(_URL, data={"csrf_token": _token(auth_client)})

        assert User.query.count() == 1

    def test_requires_csrf_token(self, auth_client: FlaskClient) -> None:
        """The right password alone is not enough."""
        response = auth_client.post(_URL, data={"password": "testpass"})

        assert response.headers["Location"].endswith(_URL)
        assert User.query.count() == 1

    def test_ends_logins_on_other_devices(
        self, route_app: Flask, auth_client: FlaskClient, auth_user: User
    ) -> None:
        """No other browser stays logged in."""
        other = route_app.test_client()
        with other.session_transaction() as session:
            session["_user_id"] = login_sessions.create(auth_user.id)
        assert _is_logged_in(other)
        _switch_browser()

        _confirm(auth_client)

        assert LoginSession.query.count() == 0
        assert not _is_logged_in(other)

    def test_clears_cookies(self, auth_client: FlaskClient) -> None:
        """The browser forgets the login and all steps in progress."""
        auth_client.set_cookie("remember_token", "anything")
        with auth_client.session_transaction() as session:
            session["steam_link"] = {"user_id": 1, "return_to": "/"}

        _confirm(auth_client)

        assert auth_client.get_cookie("remember_token") is None
        with auth_client.session_transaction() as session:
            assert set(session) <= {"_flashes"}

    def test_username_and_email_can_be_used_again(
        self, auth_client: FlaskClient, db_session, make_user
    ) -> None:
        """The user can sign up again with the same details."""
        _confirm(auth_client)

        make_user(username="testuser", email="testuser@example.com")
        db_session.commit()

        assert User.query.count() == 1
