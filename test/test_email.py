"""Tests for :mod:`src.helpers.email`."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from src.helpers import email, rate_limit
from src.helpers.email import (
    MAX_EMAILS_PER_ADDRESS,
    MAX_EMAILS_TOTAL,
    MAX_VERIFICATION_EMAILS,
    _get_client,
    _setting,
    reserve_email,
    reserve_verification_email,
    send_verification_email,
)


class TestGetClient:
    """
    Tests for :func:`src.helpers.email._get_client`.

    It is imported by name, because conftest.py replaces it in the module.
    """

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (None, True),
            ("", True),
            ("true", True),
            ("YES", True),
            ("1", True),
            ("false", False),
            ("0", False),
        ],
    )
    def test_sandbox_is_the_default(
        self,
        value: str | None,
        expected: bool,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Mail is only sent for real if the sandbox is turned off."""
        monkeypatch.setenv("MAILTRAP_API_KEY", "key")
        # MailTrap only accepts an inbox in sandbox mode.
        monkeypatch.setenv("MAILTRAP_INBOX_ID", "1" if expected else "")
        monkeypatch.delenv("MAILTRAP_USE_SANDBOX", raising=False)
        if value is not None:
            monkeypatch.setenv("MAILTRAP_USE_SANDBOX", value)

        assert _get_client().sandbox is expected


class TestSetting:
    """Tests for :func:`src.helpers.email._setting`."""

    @pytest.mark.parametrize("value", [None, "", "  "])
    def test_empty_means_unset(
        self, value: str | None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Regression test: an empty sender was used as it is."""
        monkeypatch.delenv("MAILTRAP_SENDER_EMAIL", raising=False)
        if value is not None:
            monkeypatch.setenv("MAILTRAP_SENDER_EMAIL", value)

        assert _setting("MAILTRAP_SENDER_EMAIL", "a@b.example") == "a@b.example"

    def test_configured_value_is_used(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A value replaces the default."""
        monkeypatch.setenv("MAILTRAP_SENDER_NAME", "My Site")

        assert _setting("MAILTRAP_SENDER_NAME", "OverAchiever") == "My Site"


class TestSendVerificationEmail:
    """Tests for :func:`send_verification_email`."""

    def test_username_is_escaped(self) -> None:
        """Regression test: usernames could add content to the email."""
        client = MagicMock()
        with patch.object(email, "_get_client", return_value=client):
            send_verification_email(
                "someone@example.com",
                '<a href="https://phish.example">Prize</a>',
                "https://overachiever.io/verify-email/abc",
            )

        mail = client.send.call_args.args[0]
        assert '<a href="https://phish.example">' not in mail.html
        assert "&lt;a href=" in mail.html
        assert 'href="https://overachiever.io/verify-email/abc"' in mail.html

    def test_recipient_is_not_printed(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Regression test: addresses ended up in the output of the server."""
        send_verification_email("someone@example.com", "a", "https://a.example")

        assert capsys.readouterr().out == ""


@pytest.mark.usefixtures("db_session")
class TestReserveVerificationEmail:
    """Tests for :func:`reserve_verification_email`."""

    @pytest.fixture(autouse=True)
    def _frozen_clock(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Keep each test within a single rate limit window."""
        monkeypatch.setattr(rate_limit, "time", SimpleNamespace(time=lambda: 0))

    def test_limit_per_address(self) -> None:
        """One address gets a few emails, however its case is written."""
        for _ in range(MAX_EMAILS_PER_ADDRESS):
            assert reserve_verification_email("a@example.com")
        assert not reserve_verification_email("A@example.com")
        assert reserve_verification_email("b@example.com")

    def test_total_limit(self) -> None:
        """Using many addresses does not get around the limit."""
        results = [
            reserve_email(f"{i}@example.com")
            for i in range(MAX_EMAILS_TOTAL + 5)
        ]
        assert results.count(True) == MAX_EMAILS_TOTAL

    def test_sign_ups_leave_emails_for_others(self) -> None:
        """Regression test: signing up often enough stopped all emails."""
        results = [
            reserve_verification_email(f"{i}@example.com")
            for i in range(MAX_EMAILS_TOTAL + 5)
        ]
        assert results.count(True) == MAX_VERIFICATION_EMAILS
        assert reserve_email("someone@example.com")

    def test_refused_resends_do_not_count_for_others(self) -> None:
        """One new user cannot use up the emails by asking again."""
        for _ in range(2 * MAX_EMAILS_TOTAL):
            reserve_verification_email("a@example.com")
        assert reserve_verification_email("b@example.com")
