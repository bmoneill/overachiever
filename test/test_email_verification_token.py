"""Tests for :mod:`src.models.email_verification_token`."""

from __future__ import annotations

import warnings
from datetime import timedelta

from src.helpers.clock import utc_now
from src.models.email_verification_token import (
    TOKEN_TTL_HOURS,
    EmailVerificationToken,
)


def test_token_expires(db_session, make_user) -> None:
    """A token is valid for a day, and no deprecated clock is used."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        record = EmailVerificationToken.create_for_user(make_user().id)
        lifetime = record.expires_at - utc_now()
        assert not record.is_expired

        record.expires_at = utc_now() - timedelta(seconds=1)
        assert record.is_expired

    assert timedelta(0) < timedelta(hours=TOKEN_TTL_HOURS) - lifetime
    assert lifetime > timedelta(hours=TOKEN_TTL_HOURS - 1)
