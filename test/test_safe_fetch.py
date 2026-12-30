"""Tests for :mod:`src.helpers.safe_fetch`.

The behavioural tests run against a small HTTP server on the loopback
interface.  Since loopback addresses are exactly what the module refuses to
contact, those tests use the ``allow_loopback`` fixture to lift that one rule.
"""

from __future__ import annotations

import gzip
import socket
import threading
import time
import tracemalloc
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Generator
from unittest.mock import patch

import pytest
import requests

from src.helpers import safe_fetch
from src.helpers.safe_fetch import (
    UnsafeURLError,
    fetch_public_text,
    is_public_address,
)

# Bodies of redirects, which are far larger than what may be kept in memory.
# The second one is small until it is decompressed.
_BODY_SIZE = 16 * safe_fetch.MAX_BYTES
_REDIRECT_BODIES: dict[str, tuple[str, bytes]] = {
    "/redirect-huge": ("identity", bytes(_BODY_SIZE)),
    "/redirect-gzip": ("gzip", gzip.compress(bytes(_BODY_SIZE))),
}


class _Handler(BaseHTTPRequestHandler):
    """Serves the handful of behaviours the tests need."""

    def do_GET(self) -> None:
        """Respond according to the request path."""
        self.server.paths.append(self.path)
        if self.path == "/redirect-internal":
            self.send_response(302)
            self.send_header("Location", "http://169.254.169.254/latest/")
            self.end_headers()
            return
        if self.path == "/redirect-port":
            self.send_response(302)
            self.send_header("Location", "http://8.8.8.8:6379/")
            self.end_headers()
            return
        if self.path == "/loop":
            self.send_response(302)
            self.send_header("Location", "/loop")
            self.end_headers()
            return
        if self.path in _REDIRECT_BODIES:
            encoding, body = _REDIRECT_BODIES[self.path]
            self.send_response(302)
            self.send_header("Location", "/")
            self.send_header("Content-Encoding", encoding)
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                pass  # The client does not read it.
            return
        if self.path == "/drip-headers":
            self._drip(b"HTTP/1.1 200 OK\r\nX-Slow: ")
            return
        self.send_response(404 if self.path == "/missing" else 200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        if self.path == "/drip-body":
            self._drip(b"<title>")
        elif self.path == "/huge":
            try:
                for _ in range(64):
                    self.wfile.write(b"a" * 65536)
            except OSError:
                pass  # The client stops reading early.
        else:
            self.wfile.write("<title>Café</title>".encode())

    def _drip(self, start: bytes) -> None:
        """Send one byte at a time, faster than any socket timeout."""
        try:
            self.wfile.write(start)
            for _ in range(100):
                self.wfile.write(b"a")
                self.wfile.flush()
                time.sleep(0.05)
        except OSError:
            pass  # The client hung up, as it should.

    def log_message(self, *_args: object) -> None:
        """Keep the test output quiet."""


@pytest.fixture()
def server() -> Generator[ThreadingHTTPServer, None, None]:
    """Run a local HTTP server that records the paths requested from it."""
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    httpd.daemon_threads = True
    httpd.block_on_close = False
    httpd.paths = []
    threading.Thread(
        target=httpd.serve_forever, args=(0.01,), daemon=True
    ).start()
    yield httpd
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture()
def allow_any_port() -> Generator[None, None, None]:
    """Lift the rule on ports, because the test server uses a random one."""
    with patch.object(safe_fetch, "ALLOWED_PORTS", range(65536)):
        yield


@pytest.fixture()
def allow_loopback() -> Generator[None, None, None]:
    """Treat 127.0.0.1 as public, leaving all other rules in place."""
    with patch.object(
        safe_fetch,
        "is_public_address",
        lambda address: address == "127.0.0.1" or is_public_address(address),
    ):
        yield


def _url(server: ThreadingHTTPServer, path: str = "/") -> str:
    """Return the URL of ``path`` on the local test server."""
    return f"http://127.0.0.1:{server.server_port}{path}"


class TestIsPublicAddress:
    """Tests for :func:`is_public_address`."""

    @pytest.mark.parametrize(
        "address",
        [
            "127.0.0.1",
            "0.0.0.0",
            "10.0.0.1",
            "172.16.0.1",
            "192.168.1.1",
            "169.254.169.254",
            "100.64.0.1",
            "224.0.0.1",
            "::1",
            "::",
            "fe80::1%eth0",
            "fd00::1",
            "ff02::1",
            "::ffff:127.0.0.1",
            "::ffff:169.254.169.254",
            "2002:7f00:1::",
            "64:ff9b::a9fe:a9fe",
        ],
    )
    def test_internal_addresses(self, address: str) -> None:
        """Internal addresses are rejected, however they are written."""
        assert not is_public_address(address)

    @pytest.mark.parametrize(
        "address",
        ["8.8.8.8", "2606:4700:4700::1111", "64:ff9b::808:808"],
    )
    def test_public_addresses(self, address: str) -> None:
        """Ordinary internet addresses are accepted."""
        assert is_public_address(address)


class TestFetchBlocksInternalTargets:
    """Internal destinations must never receive a request."""

    @pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "2130706433"])
    def test_loopback_is_refused(
        self, server: ThreadingHTTPServer, allow_any_port: None, host: str
    ) -> None:
        """Loopback is refused by address, by name and in decimal form."""
        with pytest.raises(UnsafeURLError, match="public address"):
            fetch_public_text(f"http://{host}:{server.server_port}/")

        assert server.paths == []

    def test_redirect_to_internal_address_is_refused(
        self,
        server: ThreadingHTTPServer,
        allow_loopback: None,
        allow_any_port: None,
    ) -> None:
        """A public page cannot redirect the server to an internal one."""
        with pytest.raises(UnsafeURLError, match="public address"):
            fetch_public_text(_url(server, "/redirect-internal"))

        assert server.paths == ["/redirect-internal"]

    def test_host_with_any_internal_address_is_refused(self) -> None:
        """One internal address among a host's records is enough to refuse."""
        records = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 80))
            for address in ("8.8.8.8", "10.0.0.1")
        ]
        with (
            patch("socket.getaddrinfo", return_value=records),
            patch("socket.create_connection") as connect,
            pytest.raises(UnsafeURLError),
        ):
            fetch_public_text("http://mixed.example/")

        connect.assert_not_called()

    def test_connects_to_the_address_that_was_checked(self) -> None:
        """The name is resolved once, so a second answer cannot differ."""
        record = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 80))
        with (
            patch("socket.getaddrinfo", return_value=[record]) as resolve,
            patch("socket.create_connection", side_effect=OSError) as connect,
            pytest.raises(requests.ConnectionError),
        ):
            fetch_public_text("http://rebind.example/")

        resolve.assert_called_once()
        assert connect.call_args.args[0] == ("8.8.8.8", 80)

    def test_environment_proxy_is_ignored(
        self, server: ThreadingHTTPServer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A proxy would connect on our behalf without the address check."""
        monkeypatch.setenv("http_proxy", _url(server))

        with pytest.raises(UnsafeURLError):
            fetch_public_text("http://10.0.0.1/")

        assert server.paths == []

    @pytest.mark.parametrize(
        "url", ["file:///etc/passwd", "ftp://example.com/", "javascript:1"]
    )
    def test_other_schemes_are_refused(self, url: str) -> None:
        """Only http and https URLs can be fetched."""
        with pytest.raises(UnsafeURLError, match="plain web address"):
            fetch_public_text(url)

    @pytest.mark.parametrize(
        "url",
        [
            "http://user:password@example.com/",
            "http://example.com\\@10.0.0.1/",
            "http://example.com\\.evil.example/",
            "http://exa mple.com/",
            "http://example.com/\r\nX-Header: 1",
            "http:///path",
            "http://",
            " http://example.com/",
        ],
    )
    def test_ambiguous_urls_are_refused(self, url: str) -> None:
        """Nothing is looked up if it is unclear which host is meant."""
        with (
            patch("socket.getaddrinfo") as resolve,
            pytest.raises(UnsafeURLError, match="plain web address"),
        ):
            fetch_public_text(url)

        resolve.assert_not_called()

    @pytest.mark.parametrize(
        ("url", "port"),
        [
            ("http://example.com", 80),
            ("HTTPS://Example.com/a b?q=é&x=@#top", 443),
            ("http://example.com:443/user@home", 443),
            ("https://[2606:4700:4700::1111]/", 443),
        ],
    )
    def test_ordinary_urls_are_accepted(self, url: str, port: int) -> None:
        """Links that people really share still work."""
        record = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", port))
        with (
            patch("socket.getaddrinfo", return_value=[record]),
            patch("socket.create_connection", side_effect=OSError) as connect,
            pytest.raises(requests.ConnectionError),
        ):
            fetch_public_text(url)

        assert connect.call_args.args[0] == ("8.8.8.8", port)

    @pytest.mark.parametrize("port", [22, 6379, 8080])
    def test_unusual_ports_are_refused(self, port: int) -> None:
        """The server cannot be used to look for services on other hosts."""
        with (
            patch("socket.getaddrinfo") as resolve,
            patch("socket.create_connection") as connect,
            pytest.raises(UnsafeURLError, match="port"),
        ):
            fetch_public_text(f"http://8.8.8.8:{port}/")

        resolve.assert_not_called()
        connect.assert_not_called()

    def test_redirect_to_unusual_port_is_refused(
        self, server: ThreadingHTTPServer, allow_loopback: None
    ) -> None:
        """The rule on ports also covers what a page redirects to."""
        with (
            patch.object(safe_fetch, "ALLOWED_PORTS", {server.server_port}),
            pytest.raises(UnsafeURLError, match="port"),
        ):
            fetch_public_text(_url(server, "/redirect-port"))

        assert server.paths == ["/redirect-port"]


@pytest.mark.usefixtures("allow_loopback", "allow_any_port")
class TestFetchLimits:
    """Tests for successful fetches and the limits placed on them."""

    def test_returns_decoded_text(self, server: ThreadingHTTPServer) -> None:
        """The body is decoded using the charset the server declared."""
        assert fetch_public_text(_url(server)) == "<title>Café</title>"

    def test_http_error_is_raised(self, server: ThreadingHTTPServer) -> None:
        """Error pages are not mistaken for content."""
        with pytest.raises(requests.HTTPError):
            fetch_public_text(_url(server, "/missing"))

    def test_large_body_is_cut_off(self, server: ThreadingHTTPServer) -> None:
        """No more than ``MAX_BYTES`` of the body are kept."""
        assert len(fetch_public_text(_url(server, "/huge"))) == (
            safe_fetch.MAX_BYTES
        )

    def test_redirects_are_limited(self, server: ThreadingHTTPServer) -> None:
        """A redirect loop ends after ``MAX_REDIRECTS`` hops."""
        with pytest.raises(requests.TooManyRedirects):
            fetch_public_text(_url(server, "/loop"))

        assert len(server.paths) == safe_fetch.MAX_REDIRECTS + 1

    @pytest.mark.parametrize("path", _REDIRECT_BODIES)
    def test_redirect_bodies_are_not_read(
        self, server: ThreadingHTTPServer, path: str
    ) -> None:
        """A redirect is followed without loading its body into memory."""
        tracemalloc.start()
        try:
            text = fetch_public_text(_url(server, path))
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()

        assert text == "<title>Café</title>"
        assert server.paths == [path, "/"]
        assert peak < 2 * safe_fetch.MAX_BYTES

    @pytest.mark.parametrize("path", ["/drip-body", "/drip-headers"])
    def test_slow_response_is_aborted(
        self, server: ThreadingHTTPServer, path: str
    ) -> None:
        """Trickling data cannot hold a thread past the total timeout."""
        start = time.monotonic()
        with (
            patch.object(safe_fetch, "TOTAL_TIMEOUT", 0.3),
            pytest.raises(UnsafeURLError, match="too long"),
        ):
            fetch_public_text(_url(server, path))

        assert time.monotonic() - start < 2
