"""Unit tests for the :func:`~src.routes._helpers` route helper utilities.

Covers:
- ``get_user_by_username`` – look-up by username
- ``load_user``            – Flask-Login user-loader callback
- ``get_platform_or_abort`` – platform slug → platform ID (or abort)
- ``get_user_or_abort``     – username → User (or abort)
- ``ALLOW_REGISTRATION``   – module-level constant default value
"""

from __future__ import annotations

import importlib.util
from unittest.mock import patch

import pytest
from werkzeug.exceptions import HTTPException

from src import login_manager
from src.helpers import login_sessions
from src.routes._helpers import (
    ALLOW_REGISTRATION,
    get_platform_or_abort,
    get_user_by_username,
    get_user_or_abort,
    load_user,
)

# ------------------------------------------------------------------
# get_user_by_username
# ------------------------------------------------------------------


class TestGetUserByUsername:
    """Tests for :func:`get_user_by_username`."""

    def test_returns_user_when_found(self, db_session, make_user) -> None:
        """Should return the matching :class:`User` for an existing username."""
        user = make_user(
            username="alice",
            email="alice@example.com",
            password_hash="hash",
        )
        db_session.commit()

        result = get_user_by_username("alice")

        assert result is not None
        assert result.id == user.id
        assert result.username == "alice"

    def test_returns_none_when_not_found(self, db_session) -> None:
        """Should return ``None`` when no user matches the username."""
        result = get_user_by_username("nonexistent")

        assert result is None


# ------------------------------------------------------------------
# load_user
# ------------------------------------------------------------------


class TestLoadUser:
    """Tests for the Flask-Login :func:`load_user` callback."""

    def test_returns_user_for_valid_token(self, db_session, make_user) -> None:
        """Should return the :class:`User` who the login belongs to."""
        user = make_user(
            username="bob",
            email="bob@example.com",
            password_hash="hash",
        )
        db_session.commit()

        result = load_user(login_sessions.create(user.id))

        assert result is not None
        assert result.id == user.id
        assert result.username == "bob"

    def test_returns_none_for_unknown_token(self, db_session) -> None:
        """Should return ``None`` when no login has the given token."""
        result = load_user("unknown")

        assert result is None


# ------------------------------------------------------------------
# get_platform_or_abort
# ------------------------------------------------------------------


class TestGetPlatformOrAbort:
    """Tests for :func:`get_platform_or_abort`."""

    @pytest.mark.parametrize(
        ("slug", "expected_id"),
        [
            ("psn", 0),
            ("xbox", 1),
            ("steam", 2),
        ],
    )
    def test_returns_platform_id_for_valid_slug(
        self,
        route_app,
        db_session,
        slug: str,
        expected_id: int,
    ) -> None:
        """Should return the integer platform ID for a known slug."""
        with route_app.test_request_context():
            result = get_platform_or_abort(slug)

        assert result == expected_id

    def test_aborts_with_redirect_for_invalid_slug(
        self,
        route_app,
        db_session,
    ) -> None:
        """Should abort with a redirect when the platform slug is unknown."""
        with route_app.test_request_context():
            with pytest.raises(HTTPException) as exc_info:
                get_platform_or_abort("nintendo")

        response = exc_info.value.response
        assert response is not None
        assert response.status_code == 302

    def test_abort_redirect_uses_custom_endpoint(
        self,
        route_app,
        db_session,
    ) -> None:
        """Should redirect to the endpoint specified by *redirect_to*."""
        with route_app.test_request_context():
            with pytest.raises(HTTPException) as exc_info:
                get_platform_or_abort("bad", redirect_to="login")

        response = exc_info.value.response
        assert response is not None
        assert "/login" in response.headers.get("Location", "")


# ------------------------------------------------------------------
# get_user_or_abort
# ------------------------------------------------------------------


class TestGetUserOrAbort:
    """Tests for :func:`get_user_or_abort`."""

    def test_returns_user_for_valid_username(
        self,
        route_app,
        db_session,
        make_user,
    ) -> None:
        """Should return the :class:`User` when the username exists."""
        user = make_user(
            username="carol",
            email="carol@example.com",
            password_hash="hash",
        )
        db_session.commit()

        with route_app.test_request_context():
            result = get_user_or_abort("carol")

        assert result is not None
        assert result.id == user.id
        assert result.username == "carol"

    def test_aborts_with_redirect_for_missing_username(
        self,
        route_app,
        db_session,
    ) -> None:
        """Should abort with a redirect when the username does not exist."""
        with route_app.test_request_context():
            with pytest.raises(HTTPException) as exc_info:
                get_user_or_abort("ghost")

        response = exc_info.value.response
        assert response is not None
        assert response.status_code == 302

    def test_abort_redirect_uses_custom_endpoint(
        self,
        route_app,
        db_session,
    ) -> None:
        """Should redirect to the endpoint specified by *redirect_to*."""
        with route_app.test_request_context():
            with pytest.raises(HTTPException) as exc_info:
                get_user_or_abort("nobody", redirect_to="login")

        response = exc_info.value.response
        assert response is not None
        assert "/login" in response.headers.get("Location", "")


# ------------------------------------------------------------------
# ALLOW_REGISTRATION
# ------------------------------------------------------------------


class TestAllowRegistration:
    """Tests for the :data:`ALLOW_REGISTRATION` module-level constant."""

    def test_can_be_enabled(self) -> None:
        """It should be ``True`` when the env var is 'true', as in tests."""
        assert ALLOW_REGISTRATION is True

    def test_is_disabled_by_default(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Regression test: the README says so, but it was enabled."""
        monkeypatch.delenv("ALLOW_REGISTRATION")
        spec = importlib.util.find_spec("src.routes._helpers")
        fresh = importlib.util.module_from_spec(spec)
        with patch.object(login_manager, "user_loader"):
            spec.loader.exec_module(fresh)

        assert fresh.ALLOW_REGISTRATION is False
