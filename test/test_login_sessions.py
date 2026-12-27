"""Tests for :mod:`src.helpers.login_sessions`."""

from __future__ import annotations

from datetime import datetime

from src.helpers import login_sessions
from src.models.login_session import LoginSession


def test_load_returns_the_user_of_the_token(db_session, make_user) -> None:
    """The user remembers which login loaded them."""
    user = make_user()
    token = login_sessions.create(user.id)

    assert login_sessions.load(token) is user
    assert user.get_id() == token


def test_only_a_hash_is_stored(db_session, make_user) -> None:
    """The database does not contain anything that logs in."""
    token = login_sessions.create(make_user().id)
    assert LoginSession.query.one().token_hash != token


def test_unknown_and_revoked_tokens_load_nobody(db_session, make_user) -> None:
    """A user ID, as older cookies hold, is not a token."""
    user = make_user()
    token = login_sessions.create(user.id)
    login_sessions.revoke(token)

    assert login_sessions.load(token) is None
    assert login_sessions.load(str(user.id)) is None


def test_expired_logins_end_and_are_deleted(db_session, make_user) -> None:
    """The server enforces the expiry, whatever the browser does."""
    user = make_user()
    token = login_sessions.create(user.id)
    LoginSession.query.one().expires_at = datetime(2000, 1, 1)

    assert login_sessions.load(token) is None

    login_sessions.create(user.id)
    assert LoginSession.query.count() == 1
