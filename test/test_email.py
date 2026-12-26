"""Tests for :mod:`src.helpers.email`."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from src.helpers import email, rate_limit
from src.helpers.email import (
    MAX_EMAILS_PER_ADDRESS,
    MAX_EMAILS_TOTAL,
    reserve_verification_email,
    send_verification_email,
)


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
            reserve_verification_email(f"{i}@example.com")
            for i in range(MAX_EMAILS_TOTAL + 5)
        ]
        assert results.count(True) == MAX_EMAILS_TOTAL
