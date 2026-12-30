"""Tests for :mod:`src.routes.verify_email`."""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from flask.testing import FlaskClient

from src.helpers import rate_limit
from src.helpers.email import MAX_EMAILS_PER_ADDRESS
from src.helpers.password_attempts import MAX_PER_ADDRESS_AND_ACCOUNT
from src.models.email_verification_token import EmailVerificationToken
from src.models.user import User


@pytest.fixture()
def pending_client(client: FlaskClient, auth_user) -> FlaskClient:
    """A client that has registered but not verified its address yet."""
    with client.session_transaction() as session:
        session["pending_verification_user_id"] = auth_user.id
    return client


class TestVerifyEmail:
    """Tests for ``/verify-email/<token>``."""

    @pytest.fixture()
    def path(self, auth_user, db_session) -> str:
        """The path of the link that was sent to the new user."""
        token = EmailVerificationToken.create_for_user(auth_user.id).token
        db_session.commit()
        return f"/verify-email/{token}"

    def test_opening_the_link_activates_nothing(
        self, client: FlaskClient, auth_user: User, path: str
    ) -> None:
        """Regression test: somebody else may have chosen the password."""
        page = client.get(path)

        assert "testuser" in page.text
        assert not auth_user.email_verified
        assert EmailVerificationToken.query.count() == 1

    def test_password_verifies_and_logs_in(
        self, client: FlaskClient, auth_user: User, path: str
    ) -> None:
        """The user has proven to own both the address and the account."""
        response = client.post(path, data={"password": "testpass"})

        assert response.headers["Location"] == "/my-games"
        assert auth_user.email_verified
        assert EmailVerificationToken.query.count() == 0
        assert client.get("/settings").status_code == 200

    def test_wrong_password(
        self, client: FlaskClient, auth_user: User, path: str
    ) -> None:
        """The page offers to choose a new password instead."""
        page = client.post(
            path, data={"password": "wrong"}, follow_redirects=True
        )

        assert "Wrong password." in page.text
        assert 'href="/forgot-password"' in page.text
        assert not auth_user.email_verified
        assert EmailVerificationToken.query.count() == 1

    def test_attempts_are_limited(
        self,
        client: FlaskClient,
        auth_user: User,
        path: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The link does not allow guessing the password."""
        monkeypatch.setattr(rate_limit, "time", SimpleNamespace(time=lambda: 0))
        for _ in range(MAX_PER_ADDRESS_AND_ACCOUNT):
            client.post(path, data={"password": "wrong"})

        client.post(path, data={"password": "testpass"})

        assert not auth_user.email_verified

    def test_expired_link(
        self, client: FlaskClient, auth_user: User, path: str, db_session
    ) -> None:
        """Even the right password does not help."""
        EmailVerificationToken.query.one().expires_at = datetime(2000, 1, 1)
        db_session.commit()

        page = client.post(
            path, data={"password": "testpass"}, follow_redirects=True
        )

        assert "invalid or has expired" in page.text
        assert not auth_user.email_verified


class TestResendVerification:
    """Tests for the ``POST /resend-verification`` endpoint."""

    @patch("src.routes.verify_email.send_verification_email")
    def test_resends_are_limited(
        self,
        mock_send: MagicMock,
        pending_client: FlaskClient,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Regression test: any number of emails could be requested."""
        monkeypatch.setattr(rate_limit, "time", SimpleNamespace(time=lambda: 0))

        for _ in range(MAX_EMAILS_PER_ADDRESS + 5):
            response = pending_client.post("/resend-verification")
            assert response.status_code == 302

        assert mock_send.call_count == MAX_EMAILS_PER_ADDRESS
        # The link in the last email that was sent must keep working.
        last_url = mock_send.call_args.args[2]
        assert last_url.endswith(EmailVerificationToken.query.one().token)

    @patch("src.routes.verify_email.send_verification_email")
    def test_link_has_the_public_address(
        self,
        mock_send: MagicMock,
        pending_client: FlaskClient,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Regression test: the link had the scheme and host of the request."""
        monkeypatch.setenv("PUBLIC_BASE_URL", "https://a.example")

        pending_client.post("/resend-verification")

        assert mock_send.call_args.args[2].startswith(
            "https://a.example/verify-email/"
        )

    @patch(
        "src.routes.verify_email.send_verification_email",
        side_effect=RuntimeError("MailTrap is down"),
    )
    def test_errors_are_logged(
        self,
        _mock_send: MagicMock,
        pending_client: FlaskClient,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Regression test: only the user learned that sending had failed."""
        response = pending_client.post(
            "/resend-verification", follow_redirects=True
        )

        assert "Failed to send verification email" in response.text
        assert "MailTrap is down" in caplog.text
