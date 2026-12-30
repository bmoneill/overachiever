"""Tests for the :func:`~src.routes.register.register` route.

Covers GET and POST behaviour for ``/register``, including
authentication guards, input validation, duplicate detection,
successful account creation, and the ``ALLOW_REGISTRATION`` toggle.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Callable
from unittest.mock import MagicMock, patch

import pytest
from flask import Flask
from flask.testing import FlaskClient

from src.helpers import rate_limit
from src.helpers.passwords import MIN_PASSWORD_LENGTH
from src.helpers.terms import TERMS_VERSION
from src.models.user import User
from src.routes.register import MAX_REGISTRATIONS_PER_ADDRESS


class TestRegisterGet:
    """GET /register tests."""

    def test_register_get_returns_200(self, client: FlaskClient) -> None:
        """An unauthenticated GET should render the registration page."""
        response = client.get("/register")

        assert response.status_code == 200

    def test_register_get_authenticated_redirects(
        self, auth_client: FlaskClient
    ) -> None:
        """An authenticated GET should redirect to /my-games."""
        response = auth_client.get("/register")

        assert response.status_code == 302
        assert response.headers["Location"].endswith("/my-games")


class TestRegisterPostValidation:
    """POST /register tests for input validation."""

    def test_register_post_empty_fields_redirects(
        self, client: FlaskClient
    ) -> None:
        """POST with empty data should redirect back to /register."""
        response = client.post(
            "/register",
            data={"username": "", "email": "", "password": ""},
        )

        assert response.status_code == 302
        assert response.headers["Location"].endswith("/register")


class TestRegisterPostDuplicate:
    """POST /register tests for duplicate username / email detection."""

    def test_register_post_duplicate_username_redirects(
        self,
        client: FlaskClient,
        db_session,
        make_user,
    ) -> None:
        """POST with an existing username should redirect to /register."""
        make_user(
            username="taken",
            email="original@example.com",
            password_hash="hash",
            email_verified=True,
        )
        db_session.commit()

        response = client.post(
            "/register",
            data={
                "username": "taken",
                "email": "new@example.com",
                "password": "secret123",
                "accept_terms": "on",
            },
        )

        assert response.status_code == 302
        assert response.headers["Location"].endswith("/register")

    def test_register_post_duplicate_email_redirects(
        self,
        client: FlaskClient,
        db_session,
        make_user,
    ) -> None:
        """POST with an existing email should redirect to /register."""
        make_user(
            username="origuser",
            email="taken@example.com",
            password_hash="hash",
            email_verified=True,
        )
        db_session.commit()

        response = client.post(
            "/register",
            data={
                "username": "brandnew",
                "email": "taken@example.com",
                "password": "secret123",
                "accept_terms": "on",
            },
        )

        assert response.status_code == 302
        assert response.headers["Location"].endswith("/register")


class TestRegisterPostSuccess:
    """POST /register tests for successful account creation."""

    def test_register_post_success_creates_user(
        self,
        client: FlaskClient,
        db_session,
    ) -> None:
        """POST with valid, unique data should create a user and redirect to the verification page."""
        response = client.post(
            "/register",
            data={
                "username": "newuser",
                "email": "newuser@example.com",
                "password": "strongpass",
                "accept_terms": "on",
            },
        )

        assert response.status_code == 302
        assert response.headers["Location"].endswith("/verify-email-sent")

        created: User | None = User.query.filter_by(username="newuser").first()
        assert created is not None
        assert created.email == "newuser@example.com"
        # The agreement is recorded with its version and time.
        assert created.terms_version == TERMS_VERSION
        assert created.terms_accepted_at is not None
        # Password should be hashed, not stored in plain text.
        assert created.password_hash != "strongpass"
        # Mark email as verified to allow subsequent operations.
        created.email_verified = True
        db_session.commit()


class TestRegisterUsernames:
    """Usernames end up in an email to an address that is not verified."""

    @pytest.mark.parametrize(
        "username",
        [
            "<b>x</b>",
            "phish.example",
            "https://phish.example",
            "two words",
            "a/b",
            "x" * 31,
        ],
    )
    @patch("src.routes.register.send_verification_email")
    def test_unsuitable_usernames_are_rejected(
        self,
        mock_send: MagicMock,
        client: FlaskClient,
        db_session,
        username: str,
    ) -> None:
        """Regression test: usernames could contain markup and links."""
        response = client.post(
            "/register",
            data={
                "username": username,
                "email": "someone@example.com",
                "password": "secret123",
                "accept_terms": "on",
            },
        )

        assert response.headers["Location"].endswith("/register")
        assert User.query.count() == 0
        mock_send.assert_not_called()


class TestRegisterRules:
    """The browser checks these too, but that can be bypassed."""

    @pytest.mark.parametrize(
        ("email", "password", "message"),
        [
            ("notanemail", "secret123", "valid email address"),
            ("someone@example.com", "a", "at least 8 characters long"),
        ],
    )
    def test_unsuitable_details_are_rejected(
        self,
        client: FlaskClient,
        db_session,
        email: str,
        password: str,
        message: str,
    ) -> None:
        """Regression test: both of these created an account."""
        response = client.post(
            "/register",
            data={
                "username": "newcomer",
                "email": email,
                "password": password,
                "accept_terms": "on",
            },
            follow_redirects=True,
        )

        assert message in response.text
        assert User.query.count() == 0

    def test_form_states_the_password_length(self, client: FlaskClient) -> None:
        """The number in the form has to match the rule."""
        assert (
            f'minlength="{MIN_PASSWORD_LENGTH}"' in client.get("/register").text
        )


class TestRegistrationLimit:
    """One client cannot use up the emails for all new users."""

    @staticmethod
    def _register(client: FlaskClient, number: int, address: str) -> str:
        """Sign up from the given address and return the resulting page."""
        return client.post(
            "/register",
            data={
                "username": f"newcomer{number}",
                "email": f"{number}@example.com",
                "password": "secret123",
                "accept_terms": "on",
            },
            headers={"X-Forwarded-For": address},
            follow_redirects=True,
        ).text

    @pytest.mark.parametrize("proxies", [0, 1])
    def test_limit_per_address(
        self,
        route_app: Flask,
        client: FlaskClient,
        db_session,
        monkeypatch: pytest.MonkeyPatch,
        proxies: int,
    ) -> None:
        """Without the setting, nobody can sign up for all the others."""
        monkeypatch.setattr(rate_limit, "time", SimpleNamespace(time=lambda: 0))
        monkeypatch.setitem(route_app.config, "TRUSTED_PROXY_COUNT", proxies)

        for i in range(MAX_REGISTRATIONS_PER_ADDRESS):
            self._register(client, i, "1.1.1.1")
        page = self._register(client, 100, "1.1.1.1")
        assert ("Too many accounts" in page) is bool(proxies)

        self._register(client, 101, "2.2.2.2")
        assert User.query.filter_by(username="newcomer101").count() == 1


class TestRegisterTwice:
    """The form can be submitted twice, e.g. by a double click."""

    @patch("src.routes.register.send_verification_email")
    def test_second_request_is_told_that_the_name_is_taken(
        self,
        mock_send: MagicMock,
        client: FlaskClient,
        db_session,
        run_before_insert: Callable[[str, str], None],
    ) -> None:
        """Regression test: one of two identical requests got a 500."""
        run_before_insert(
            "users",
            "INSERT INTO users (username, email, password_hash,"
            " email_verified) VALUES ('newcomer', 's@example.com', 'h', 0)",
        )
        response = client.post(
            "/register",
            data={
                "username": "newcomer",
                "email": "s@example.com",
                "password": "secret123",
                "accept_terms": "on",
            },
            follow_redirects=True,
        )

        assert response.status_code == 200
        assert "already taken" in response.text
        mock_send.assert_not_called()


class TestRegisterEmailLimit:
    """Registration works even if no email may be sent at the moment."""

    @patch("src.routes.register.send_verification_email")
    @patch("src.routes.register.reserve_verification_email", return_value=False)
    def test_account_is_created_without_email(
        self,
        _mock_reserve: MagicMock,
        mock_send: MagicMock,
        client: FlaskClient,
        db_session,
    ) -> None:
        """The user is told to request the email again later."""
        response = client.post(
            "/register",
            data={
                "username": "newcomer",
                "email": "someone@example.com",
                "password": "secret123",
                "accept_terms": "on",
            },
            follow_redirects=True,
        )

        mock_send.assert_not_called()
        assert User.query.filter_by(username="newcomer").count() == 1
        assert "couldn&#39;t send the verification" in response.text


class TestVerificationLink:
    """The link in the email leads to the public address of the site."""

    @pytest.mark.parametrize(
        ("configured", "expected"),
        [
            ("", "http://localhost:8001"),
            ("https://a.example", "https://a.example"),
        ],
    )
    @patch("src.routes.register.send_verification_email")
    def test_address(
        self,
        mock_send: MagicMock,
        client: FlaskClient,
        monkeypatch: pytest.MonkeyPatch,
        configured: str,
        expected: str,
    ) -> None:
        """Regression test: it had the scheme and host of the request."""
        monkeypatch.setenv("PUBLIC_BASE_URL", configured)

        client.post(
            "/register",
            data={
                "username": "newcomer",
                "email": "someone@example.com",
                "password": "secret123",
                "accept_terms": "on",
            },
        )

        assert mock_send.call_args.args[2].startswith(
            f"{expected}/verify-email/"
        )


class TestRegisterDisabled:
    """Tests for the ``ALLOW_REGISTRATION`` toggle."""

    @patch("src.routes.register.ALLOW_REGISTRATION", False)
    def test_register_disabled_redirects_to_login(
        self, client: FlaskClient
    ) -> None:
        """When registration is disabled, GET should redirect to /login."""
        response = client.get("/register")

        assert response.status_code == 302
        assert response.headers["Location"].endswith("/login")


class TestRegisterAgreement:
    """New users have to agree to the Terms and the Privacy Policy."""

    def test_form_asks_for_agreement(self, client: FlaskClient) -> None:
        """The box is required, not ticked, and links to both documents."""
        html = client.get("/register").text

        assert '<input type="checkbox" name="accept_terms" required />' in html
        assert 'href="/terms" target="_blank"' in html
        assert 'href="/privacy" target="_blank"' in html

    @pytest.mark.parametrize("answer", [{}, {"accept_terms": ""}])
    @patch("src.routes.register.send_verification_email")
    def test_no_account_without_agreement(
        self,
        mock_send: MagicMock,
        client: FlaskClient,
        db_session,
        answer: dict[str, str],
    ) -> None:
        """A request without the ticked box creates nothing."""
        response = client.post(
            "/register",
            data={
                "username": "newcomer",
                "email": "someone@example.com",
                "password": "secret123",
                **answer,
            },
            follow_redirects=True,
        )

        assert "agree to the" in response.text
        assert User.query.count() == 0
        mock_send.assert_not_called()
