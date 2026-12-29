"""Tests for resending emails in :mod:`src.routes.verify_email`."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from flask.testing import FlaskClient

from src.helpers import rate_limit
from src.helpers.email import MAX_EMAILS_PER_ADDRESS
from src.models.email_verification_token import EmailVerificationToken


@pytest.fixture()
def pending_client(client: FlaskClient, auth_user) -> FlaskClient:
    """A client that has registered but not verified its address yet."""
    with client.session_transaction() as session:
        session["pending_verification_user_id"] = auth_user.id
    return client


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
