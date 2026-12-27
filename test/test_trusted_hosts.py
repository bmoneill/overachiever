"""Tests for :mod:`src.helpers.trusted_hosts` and its use by the app."""

from __future__ import annotations

import pytest

from src import app as src_app
from src.helpers.trusted_hosts import DEFAULT_TRUSTED_HOSTS, get_trusted_hosts


class TestGetTrustedHosts:
    """Tests for :func:`get_trusted_hosts`."""

    @pytest.mark.parametrize("value", [None, "", " , "])
    def test_defaults_when_not_configured(
        self, value: str | None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A missing or blank setting must not turn the check off."""
        monkeypatch.delenv("TRUSTED_HOSTS", raising=False)
        if value is not None:
            monkeypatch.setenv("TRUSTED_HOSTS", value)

        assert get_trusted_hosts() == ["localhost"]

    def test_parses_comma_separated_list(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Host names are split on commas and trimmed."""
        monkeypatch.setenv("TRUSTED_HOSTS", "a.example, .b.example,")

        assert get_trusted_hosts() == ["a.example", ".b.example"]


class TestHostHeaderIsChecked:
    """The real application must only answer to trusted hosts."""

    @pytest.fixture(autouse=True)
    def _default_hosts(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Use the defaults, whatever the local environment configures."""
        assert src_app.config["TRUSTED_HOSTS"]
        monkeypatch.setitem(
            src_app.config, "TRUSTED_HOSTS", list(DEFAULT_TRUSTED_HOSTS)
        )

    @pytest.mark.parametrize(
        "host",
        [
            "evil.example",
            "localhost.evil.example",
            "169.254.169.254",
            "overachiever.io",
        ],
    )
    @pytest.mark.parametrize("path", ["/login", "/resend-verification"])
    def test_unknown_host_is_rejected(self, host: str, path: str) -> None:
        """Requests for any other host get a 400 response."""
        response = src_app.test_client().open(
            path,
            method="POST" if path == "/resend-verification" else "GET",
            base_url=f"http://{host}",
        )

        assert response.status_code == 400

    @pytest.mark.parametrize("host", ["localhost", "localhost:5000"])
    def test_trusted_host_is_served(self, host: str) -> None:
        """Known hosts work, with or without a port."""
        response = src_app.test_client().get(
            "/login", base_url=f"http://{host}"
        )

        assert response.status_code == 200
