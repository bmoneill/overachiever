"""Tests for :mod:`src.helpers.terms`."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from src.helpers.terms import TERMS_VERSION, record_acceptance
from src.models.user import User

_STATIC = Path(__file__).parent.parent / "src" / "static"


def _utc_now() -> datetime:
    """Return the current UTC time without a time zone, as it is stored."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def test_record_acceptance() -> None:
    """The user gets the current version and UTC time."""
    user = User()

    before = _utc_now()
    record_acceptance(user)

    assert user.terms_version == TERMS_VERSION
    assert before <= user.terms_accepted_at <= _utc_now()


@pytest.mark.parametrize("filename", ["tos.md", "privacy.md"])
def test_version_matches_the_document(filename: str) -> None:
    """A changed document needs a new version."""
    date = datetime.strptime(TERMS_VERSION, "%Y-%m-%d")
    expected = f"Last Updated: {date:%B} {date.day}, {date.year}"

    assert expected in (_STATIC / filename).read_text(encoding="utf-8")
