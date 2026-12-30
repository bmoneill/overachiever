"""Tests for :mod:`src.helpers.account_emails`."""

from __future__ import annotations

from typing import Callable
from unittest.mock import MagicMock, patch

import pytest

from src.helpers import email
from src.helpers.account_emails import (
    send_email_change_email,
    send_email_changed_notice,
    send_password_reset_email,
)

_URL = "https://a.example/page/token"


@pytest.mark.parametrize(
    "send", [send_password_reset_email, send_email_change_email]
)
def test_link(send: Callable[[str, str, str], None]) -> None:
    """Both versions of the email contain the link, and no other markup."""
    client = MagicMock()
    with patch.object(email, "_get_client", return_value=client):
        send("a@example.com", "<b>ben</b>", _URL)

    mail = client.send.call_args.args[0]
    assert mail.to[0].email == "a@example.com"
    assert _URL in mail.text
    assert f'href="{_URL}"' in mail.html
    assert "<b>" not in mail.html
    assert "expires in one hour" in mail.text and "one hour" in mail.html


def test_notice() -> None:
    """The previous address gets no link."""
    client = MagicMock()
    with patch.object(email, "_get_client", return_value=client):
        send_email_changed_notice("a@example.com", "ben")

    mail = client.send.call_args.args[0]
    assert "The account ben now uses a different email address." in mail.text
    assert "http" not in mail.html
