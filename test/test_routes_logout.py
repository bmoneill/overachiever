"""Tests for :mod:`src.routes.logout`.

Verifies that the form in the navigation bar logs the user out, and that
nothing else does.
"""

from __future__ import annotations

import re

from flask import Flask, g
from flask.testing import FlaskClient

from src.models.login_session import LoginSession


def _token(client: FlaskClient) -> str:
    """Return the CSRF token of the form in the navigation bar."""
    form = re.search(
        r'action="/logout">.*?name="csrf_token" value="([^"]+)"',
        client.get("/settings").text,
        re.DOTALL,
    )
    assert form is not None
    return form.group(1)


class TestLogoutRoute:
    """Tests for the ``POST /logout`` endpoint."""

    def test_logout_authenticated_redirects_to_login(
        self, auth_client: FlaskClient
    ) -> None:
        """The login ends, and the user gets to the login page."""
        response = auth_client.post(
            "/logout", data={"csrf_token": _token(auth_client)}
        )

        assert response.status_code == 302
        assert response.headers["Location"].endswith("/login")
        assert LoginSession.query.count() == 0

    def test_link_does_not_log_out(self, auth_client: FlaskClient) -> None:
        """Regression test: any website could send visitors to /logout."""
        assert auth_client.get("/logout").status_code == 405
        assert LoginSession.query.count() == 1

    def test_requires_csrf_token(self, auth_client: FlaskClient) -> None:
        """A forged form changes nothing."""
        response = auth_client.post("/logout", follow_redirects=True)

        assert "This form has expired." in response.text
        assert LoginSession.query.count() == 1

    def test_ended_login_leads_to_login_page(
        self, auth_client: FlaskClient, db_session
    ) -> None:
        """The user does not get back here after logging in again."""
        token = _token(auth_client)
        LoginSession.query.delete()
        db_session.commit()
        g.pop("_login_user", None)

        response = auth_client.post("/logout", data={"csrf_token": token})

        assert response.headers["Location"] == "/login"

    def test_form_does_not_expire_before_the_session(
        self, route_app: Flask
    ) -> None:
        """A page may have been open for hours before the user logs out."""
        assert route_app.config["WTF_CSRF_TIME_LIMIT"] is None

    def test_visitors_get_no_form(self, client: FlaskClient) -> None:
        """Its token would set a session cookie for every visitor."""
        response = client.get("/login")

        assert 'action="/logout"' not in response.text
        assert "Set-Cookie" not in response.headers
