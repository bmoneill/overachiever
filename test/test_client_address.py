"""Tests for :mod:`src.helpers.client_address`."""

from __future__ import annotations

import pytest
from flask import Flask

from src.helpers.client_address import (
    get_client_address,
    get_trusted_proxy_count,
)


def _address(
    peer: str, forwarded: list[str] | None = None, proxies: int = 0
) -> str | None:
    """Return the address found for a request from ``peer``."""
    app = Flask(__name__)
    app.config["TRUSTED_PROXY_COUNT"] = proxies
    headers = [("X-Forwarded-For", value) for value in forwarded or []]
    with app.test_request_context(
        headers=headers, environ_base={"REMOTE_ADDR": peer}
    ):
        return get_client_address()


class TestWithoutProxy:
    """The header is ignored unless the setting allows it."""

    def test_public_address_is_used(self) -> None:
        """Clients that connect directly are told apart."""
        assert _address("8.8.8.8") == "8.8.8.8"

    def test_header_can_not_be_forged(self) -> None:
        """Anyone who connects directly can send the header."""
        assert _address("8.8.8.8", ["1.1.1.1"]) == "8.8.8.8"

    @pytest.mark.parametrize(
        "peer", ["127.0.0.1", "::1", "172.18.0.1", "10.0.0.2", "", "bad"]
    )
    def test_private_address_is_unknown(self, peer: str) -> None:
        """It may be a proxy, whose address all visitors would share."""
        assert _address(peer, ["1.1.1.1"]) is None


class TestBehindProxy:
    """The last entries of the header were added by the proxies."""

    def test_only_last_entry_counts(self) -> None:
        """The client can send entries of its own, which come first."""
        assert _address("127.0.0.1", ["9.9.9.9, 1.1.1.1"], 1) == "1.1.1.1"
        assert _address("127.0.0.1", ["9.9.9.9", "1.1.1.1"], 1) == "1.1.1.1"

    def test_several_proxies(self) -> None:
        """Each proxy adds the address it was contacted from."""
        header = ["9.9.9.9, 1.1.1.1, 10.0.0.5"]
        assert _address("127.0.0.1", header, 2) == "1.1.1.1"

    def test_private_visitors_are_told_apart(self) -> None:
        """The proxy may serve a local network."""
        assert _address("127.0.0.1", ["192.168.0.7"], 1) == "192.168.0.7"

    @pytest.mark.parametrize("header", [None, [""], ["unknown"], ["1.1.1.1, "]])
    def test_missing_address_is_unknown(self, header: list[str] | None) -> None:
        """A proxy that does not state the address must not block everybody."""
        assert _address("127.0.0.1", header, 1) is None


def test_ipv6_clients_are_identified_by_their_network() -> None:
    """A single client can use any address of its network."""
    network = "2606:4700:0:1::/64"
    assert _address("2606:4700:0:1::1") == network
    assert _address("2606:4700:0:1:abcd::2") == network
    assert _address("::ffff:8.8.8.8") == "8.8.8.8"


@pytest.mark.parametrize(
    ("value", "expected"), [(None, 0), ("", 0), ("0", 0), (" 2 ", 2)]
)
def test_setting(
    value: str | None, expected: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No proxy is trusted by default."""
    monkeypatch.delenv("TRUSTED_PROXY_COUNT", raising=False)
    if value is not None:
        monkeypatch.setenv("TRUSTED_PROXY_COUNT", value)

    assert get_trusted_proxy_count() == expected


@pytest.mark.parametrize("value", ["true", "-1", "10.0.0.1"])
def test_unusable_setting(value: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """The mistake is reported instead of turning the limits off."""
    monkeypatch.setenv("TRUSTED_PROXY_COUNT", value)

    with pytest.raises(RuntimeError, match="TRUSTED_PROXY_COUNT must be"):
        get_trusted_proxy_count()
