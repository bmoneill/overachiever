"""Tests for resetting a forgotten password with an emailed link."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from urllib.parse import urlsplit

import pytest
from flask import Flask
from flask.testing import FlaskClient
from werkzeug.security import check_password_hash

from src.helpers import account_tokens, login_sessions, rate_limit
from src.helpers.email import MAX_EMAILS_PER_ADDRESS
from src.models.account_token import AccountToken
from src.models.email_verification_token import EmailVerificationToken
from src.models.login_session import LoginSession
from src.models.user import User
from src.routes.forgot_password import MAX_REQUESTS_PER_ADDRESS


@pytest.fixture(autouse=True)
def _frozen_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep each test within a single rate limit window."""
    monkeypatch.setattr(rate_limit, "time", SimpleNamespace(time=lambda: 0))


@pytest.fixture()
def mock_send() -> Iterator[MagicMock]:
    """Replace the function that sends the email."""
    with patch("src.helpers.password_reset.send_password_reset_email") as mock:
        yield mock


@pytest.fixture()
def user(auth_user: User, db_session) -> User:
    """A verified user with the password ``testpass``."""
    auth_user.email_verified = True
    db_session.commit()
    return auth_user


def _request_link(client: FlaskClient, mock_send: MagicMock, email: str) -> str:
    """Ask for a link and return the path it leads to."""
    client.post("/forgot-password", data={"email": email})
    return urlsplit(mock_send.call_args.args[2]).path


class TestForgotPassword:
    """Tests for ``/forgot-password``."""

    def test_login_page_links_to_it(self, client: FlaskClient) -> None:
        """Users find the page where they need it."""
        assert 'href="/forgot-password"' in client.get("/login").text
        assert client.get("/forgot-password").status_code == 200

    def test_answer_does_not_tell_whether_there_is_an_account(
        self, client: FlaskClient, user: User, mock_send: MagicMock
    ) -> None:
        """Otherwise anyone could find out who uses the site."""
        pages = [
            client.post(
                "/forgot-password", data={"email": email}, follow_redirects=True
            ).text
            for email in ("testuser@example.com", "nobody@example.com")
        ]

        assert "If an account has this email address" in pages[0]
        assert pages[0] == pages[1]
        assert mock_send.call_count == 1

    def test_search_happens_in_the_background(
        self, client: FlaskClient, user: User
    ) -> None:
        """The time until the answer would tell the difference as well."""
        with patch("src.routes.forgot_password.run_in_background") as mock_run:
            client.post(
                "/forgot-password", data={"email": "testuser@example.com"}
            )

        assert mock_run.call_args.args[1:] == ("testuser@example.com",)
        assert AccountToken.query.count() == 0

    def test_link_goes_to_the_stored_address(
        self,
        client: FlaskClient,
        user: User,
        mock_send: MagicMock,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """What was entered is only used to find the account."""
        monkeypatch.setenv("PUBLIC_BASE_URL", "https://a.example")

        client.post("/forgot-password", data={"email": "TestUser@EXAMPLE.com"})

        address, username, url = mock_send.call_args.args
        assert (address, username) == ("testuser@example.com", "testuser")
        assert url.startswith("https://a.example/reset-password/")

    def test_only_a_hash_is_stored(
        self, client: FlaskClient, user: User, mock_send: MagicMock
    ) -> None:
        """The database does not contain anything that resets a password."""
        path = _request_link(client, mock_send, "testuser@example.com")
        assert AccountToken.query.one().token_hash not in path

    def test_emails_are_limited(
        self, client: FlaskClient, user: User, mock_send: MagicMock
    ) -> None:
        """Nobody can be flooded, and the last link that was sent works."""
        for _ in range(MAX_EMAILS_PER_ADDRESS + 3):
            path = _request_link(client, mock_send, "testuser@example.com")

        assert mock_send.call_count == MAX_EMAILS_PER_ADDRESS
        assert client.get(path).status_code == 200

    def test_requests_are_limited(
        self, route_app: Flask, client: FlaskClient, db_session
    ) -> None:
        """One client cannot keep asking for all kinds of addresses."""
        with (
            patch.dict(route_app.config, TRUSTED_PROXY_COUNT=1),
            patch("src.routes.forgot_password.run_in_background") as mock_run,
        ):
            for i in range(MAX_REQUESTS_PER_ADDRESS + 5):
                client.post(
                    "/forgot-password",
                    data={"email": f"{i}@example.com"},
                    headers={"X-Forwarded-For": "1.1.1.1"},
                )

        assert mock_run.call_count == MAX_REQUESTS_PER_ADDRESS


class TestResetPassword:
    """Tests for ``/reset-password/<token>``."""

    def test_new_password_replaces_the_old_one(
        self, client: FlaskClient, user: User, mock_send: MagicMock, db_session
    ) -> None:
        """All logins end, since they may not be the user's."""
        login_sessions.create(user.id)
        db_session.commit()
        path = _request_link(client, mock_send, "testuser@example.com")
        assert "testuser" in client.get(path).text

        response = client.post(path, data={"password": "new password"})

        assert response.headers["Location"] == "/login"
        assert check_password_hash(user.password_hash, "new password")
        assert LoginSession.query.count() == 0

    def test_link_works_once(
        self, client: FlaskClient, user: User, mock_send: MagicMock
    ) -> None:
        """Opening the page does not count, but saving a password does."""
        path = _request_link(client, mock_send, "testuser@example.com")
        for _ in range(2):
            assert client.get(path).status_code == 200
        client.post(path, data={"password": "new password"})

        page = client.post(
            path, data={"password": "other password"}, follow_redirects=True
        )

        assert "This link is invalid or has expired." in page.text
        assert check_password_hash(user.password_hash, "new password")

    def test_link_used_by_another_request_meanwhile(
        self, client: FlaskClient, user: User, mock_send: MagicMock
    ) -> None:
        """Only one of two requests at the same time can succeed."""
        path = _request_link(client, mock_send, "testuser@example.com")
        with patch.object(account_tokens, "consume", return_value=False):
            client.post(path, data={"password": "new password"})

        assert check_password_hash(user.password_hash, "testpass")

    def test_link_expires(
        self,
        client: FlaskClient,
        user: User,
        mock_send: MagicMock,
        db_session,
    ) -> None:
        """An old email in somebody's mailbox is useless."""
        path = _request_link(client, mock_send, "testuser@example.com")
        AccountToken.query.one().expires_at = datetime(2000, 1, 1)
        db_session.commit()

        assert client.get(path).headers["Location"] == "/forgot-password"
        client.post(path, data={"password": "new password"})
        assert check_password_hash(user.password_hash, "testpass")

    def test_link_for_something_else_is_refused(
        self, client: FlaskClient, user: User, db_session
    ) -> None:
        """Confirming an address must not allow setting the password."""
        token = account_tokens.create(
            user.id, account_tokens.EMAIL_CHANGE, "new@example.com"
        )
        db_session.commit()

        assert client.get(f"/reset-password/{token}").status_code == 302

    def test_short_password_is_refused(
        self, client: FlaskClient, user: User, mock_send: MagicMock
    ) -> None:
        """The link can be used again after the mistake."""
        path = _request_link(client, mock_send, "testuser@example.com")

        page = client.post(
            path, data={"password": "short"}, follow_redirects=True
        )

        assert "at least 8 characters long" in page.text
        assert page.request.path == path


class TestUnverifiedAccount:
    """The owner of an address can take over an account made with it."""

    @pytest.fixture()
    def path(
        self, client: FlaskClient, auth_user: User, mock_send: MagicMock
    ) -> str:
        """A link for an account that a stranger may have made."""
        EmailVerificationToken.create_for_user(auth_user.id)
        return _request_link(client, mock_send, "testuser@example.com")

    def test_reset_verifies_the_address(
        self, client: FlaskClient, auth_user: User, path: str
    ) -> None:
        """The stranger's password stops working."""
        client.post(
            path, data={"password": "new password", "accept_terms": "on"}
        )

        assert auth_user.email_verified
        assert auth_user.terms_version is not None
        assert check_password_hash(auth_user.password_hash, "new password")
        assert EmailVerificationToken.query.count() == 0

    def test_owner_has_to_agree_to_the_terms(
        self, client: FlaskClient, auth_user: User, path: str
    ) -> None:
        """Only the stranger has done so yet."""
        assert 'name="accept_terms"' in client.get(path).text

        page = client.post(
            path, data={"password": "new password"}, follow_redirects=True
        )

        assert "agree to the Terms" in page.text
        assert not auth_user.email_verified
