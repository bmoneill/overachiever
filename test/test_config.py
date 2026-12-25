"""Tests for :mod:`src.config`."""

from __future__ import annotations

import pytest
from flask import Flask

from src import app as src_app
from src.config import PLACEHOLDER_SECRET_KEY, configure, env_flag


class TestEnvFlag:
    """Tests for :func:`env_flag`."""

    @pytest.mark.parametrize("default", [True, False])
    @pytest.mark.parametrize("value", [None, "", " "])
    def test_default_applies_when_not_configured(
        self, value: str | None, default: bool, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A missing or blank variable yields the default."""
        monkeypatch.delenv("SOME_FLAG", raising=False)
        if value is not None:
            monkeypatch.setenv("SOME_FLAG", value)

        assert env_flag("SOME_FLAG", default) is default

    @pytest.mark.parametrize(
        ("value", "expected"),
        [("true", True), ("Yes", True), ("1", True), ("false", False)]
        + [("0", False), ("no", False), ("ture", False)],
    )
    def test_values(
        self, value: str, expected: bool, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Only clear confirmations turn a flag on."""
        monkeypatch.setenv("SOME_FLAG", value)

        assert env_flag("SOME_FLAG", not expected) is expected


class TestConfigure:
    """Tests for :func:`configure`."""

    @pytest.mark.parametrize("key", [None, "", " ", PLACEHOLDER_SECRET_KEY])
    def test_secret_key_is_required(
        self, key: str | None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Regression test: each worker made up its own key without one.

        The key in ``.env.example`` is public, so it is refused as well.
        """
        monkeypatch.delenv("SECRET_KEY", raising=False)
        if key is not None:
            monkeypatch.setenv("SECRET_KEY", key)

        with pytest.raises(RuntimeError, match="SECRET_KEY is not set"):
            configure(Flask(__name__))

    def test_session_cookie_is_protected(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Regression test: the cookie had neither of these attributes."""
        monkeypatch.delenv("SESSION_COOKIE_SECURE", raising=False)
        monkeypatch.setenv("SECRET_KEY", "k")
        app = Flask(__name__)
        configure(app)

        assert app.secret_key == "k"
        assert app.config["SESSION_COOKIE_SECURE"] is True
        assert app.config["SESSION_COOKIE_SAMESITE"] == "Lax"
        assert app.config["SESSION_COOKIE_HTTPONLY"] is True

    def test_plain_http_can_be_allowed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Without HTTPS nobody could log in otherwise."""
        monkeypatch.setenv("SESSION_COOKIE_SECURE", "false")
        app = Flask(__name__)
        configure(app)

        assert app.config["SESSION_COOKIE_SECURE"] is False

    def test_real_application_is_configured(self) -> None:
        """The settings must actually be used."""
        response = src_app.test_client().post("/resend-verification")

        assert "SameSite=Lax" in response.headers["Set-Cookie"]
