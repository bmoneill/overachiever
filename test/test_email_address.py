"""Tests for :mod:`src.helpers.email_address`."""

from __future__ import annotations

import pytest

from src.helpers.email_address import normalize_email


@pytest.mark.parametrize(
    ("entered", "stored"),
    [
        ("ben@example.com", "ben@example.com"),
        (" Ben.O'Neill+a@Mail.example.com ", "Ben.O'Neill+a@Mail.example.com"),
        ("a@bücher.example", "a@xn--bcher-kva.example"),
    ],
)
def test_valid_addresses(entered: str, stored: str) -> None:
    """Addresses are only changed where they have to be."""
    assert normalize_email(entered) == stored


@pytest.mark.parametrize(
    "address",
    [
        "",
        "notanemail",
        "@example.com",
        "a@",
        "a@localhost",
        "a@example..com",
        "a@-example.com",
        "a b@example.com",
        "a@b@example.com",
        "a@example.com\nBcc: b@example.com",
        "<a@example.com>",
        "é@example.com",
        f"a@{'b' * 64}.com",
        f"{'a' * 250}@example.com",
    ],
)
def test_invalid_addresses(address: str) -> None:
    """Nothing that could not receive an email is accepted."""
    assert normalize_email(address) is None
