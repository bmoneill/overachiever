"""Tests for :mod:`src.helpers.operator_contact`."""

from __future__ import annotations

import pytest

from src.helpers.operator_contact import (
    DEFAULT_CONTACT,
    get_operator_contact,
    insert_contact,
)


@pytest.mark.parametrize("value", [None, "", "  "])
def test_default(value: str | None, monkeypatch: pytest.MonkeyPatch) -> None:
    """Without the setting, no one is named."""
    monkeypatch.delenv("OPERATOR_CONTACT", raising=False)
    if value is not None:
        monkeypatch.setenv("OPERATOR_CONTACT", value)

    assert get_operator_contact() == DEFAULT_CONTACT


def test_contact_is_escaped(monkeypatch: pytest.MonkeyPatch) -> None:
    """The page inserts the document without escaping it again."""
    monkeypatch.setenv("OPERATOR_CONTACT", "Jo <jo@site.example>")

    assert (
        insert_contact("<p>contact: {contact}</p>")
        == "<p>contact: Jo &lt;jo@site.example&gt;</p>"
    )
