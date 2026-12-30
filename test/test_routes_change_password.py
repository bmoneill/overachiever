"""Tests for :mod:`src.routes.change_password`."""

from __future__ import annotations

import re
from unittest.mock import patch

from flask import Flask, g
from flask.testing import FlaskClient
from werkzeug.security import check_password_hash
from werkzeug.test import TestResponse

from src.helpers import account_tokens, login_sessions
from src.models.account_token import AccountToken
from src.models.login_session import LoginSession
from src.models.user import User

_URL = "/settings/password"


def _change(client: FlaskClient, current: str, new: str) -> TestResponse:
    """Submit the form."""
    token = re.search(
        r'name="csrf_token" value="([^"]+)"', client.get(_URL).text
    )
    assert token is not None
    return client.post(
        _URL,
        data={
            "csrf_token": token.group(1),
            "current_password": current,
            "password": new,
        },
        follow_redirects=True,
    )


def test_settings_link_to_it(auth_client: FlaskClient) -> None:
    """Users find the page."""
    assert f'href="{_URL}"' in auth_client.get("/settings").text


def test_password_is_changed(
    auth_client: FlaskClient, auth_user: User, db_session
) -> None:
    """Other devices are logged out, this one is not."""
    login_sessions.create(auth_user.id)
    account_tokens.create(auth_user.id, account_tokens.PASSWORD_RESET, "a@b.c")
    db_session.commit()

    page = _change(auth_client, "testpass", "new password")

    assert page.request.path == "/settings"
    assert "Your password has been changed." in page.text
    assert check_password_hash(auth_user.password_hash, "new password")
    assert LoginSession.query.count() == 1
    assert AccountToken.query.count() == 0
    g.pop("_login_user", None)
    assert auth_client.get("/settings").status_code == 200


def test_wrong_password_changes_nothing(
    auth_client: FlaskClient, auth_user: User
) -> None:
    """Whoever uses this browser may not be the owner."""
    page = _change(auth_client, "wrong", "new password")

    assert "Wrong password." in page.text
    assert check_password_hash(auth_user.password_hash, "testpass")


def test_short_password_is_refused(
    auth_client: FlaskClient, auth_user: User
) -> None:
    """The same rule applies as for new accounts."""
    page = _change(auth_client, "testpass", "short")

    assert "at least 8 characters long" in page.text
    assert check_password_hash(auth_user.password_hash, "testpass")


def test_password_reset_meanwhile_wins(
    auth_client: FlaskClient, auth_user: User, db_session
) -> None:
    """Someone who knows the old password cannot undo the reset."""

    def check(_hash: str, _password: str) -> bool:
        """Accept the password after it was changed by another request."""
        connection = db_session.connection().connection.driver_connection
        connection.execute("UPDATE users SET password_hash = 'reset'")
        connection.commit()
        return True

    with patch(
        "src.routes.change_password.check_password_hash", side_effect=check
    ):
        page = _change(auth_client, "testpass", "new password")

    assert "changed on another device" in page.text
    db_session.expire_all()
    assert auth_user.password_hash == "reset"


def test_login_with_a_password_changed_meanwhile(
    client: FlaskClient, auth_user: User, db_session
) -> None:
    """Changing the password also ends logins that are just starting."""
    auth_user.email_verified = True
    db_session.commit()

    def check(_hash: str, _password: str) -> bool:
        """Accept the password after it was changed by another request."""
        connection = db_session.connection().connection.driver_connection
        connection.execute("UPDATE users SET password_hash = 'reset'")
        connection.commit()
        return True

    with patch("src.routes.login.check_password_hash", side_effect=check):
        page = client.post(
            "/login",
            data={"username": "testuser", "password": "testpass"},
            follow_redirects=True,
        )

    assert "Invalid username or password." in page.text
    assert LoginSession.query.count() == 0


def test_requires_login_and_csrf_token(
    route_app: Flask, auth_client: FlaskClient, auth_user: User
) -> None:
    """Neither visitors nor other websites can change anything."""
    data = {"current_password": "testpass", "password": "new password"}
    auth_client.post(_URL, data=data)
    g.pop("_login_user", None)
    response = route_app.test_client().post(_URL, data=data)

    assert "/login" in response.headers["Location"]
    assert check_password_hash(auth_user.password_hash, "testpass")
