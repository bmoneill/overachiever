"""Tests for :mod:`src.helpers.image_cache`.

Verifies that:
- The cache filename is derived from a stable, process-restart-proof hash.
- Already-cached files are not re-fetched over the network.
- Missing files are downloaded in the background and appear only once complete.
- Failed downloads are neither cached nor repeated on every page view.

All network calls are mocked, and files are written to a temporary directory.

Note: The module-level ``autouse`` ``mock_image_cache`` fixture in
``conftest.py`` patches *references* to ``get_image_path`` in other modules.
The tests here import the function directly, so they always exercise the real
implementation despite that fixture being active.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from types import SimpleNamespace
from typing import Generator
from unittest.mock import MagicMock, patch

import pytest
import requests
from flask import Flask

from src.helpers import image_cache
from src.helpers.image_cache import (
    check_image,
    fetch_image,
    get_image_path,
    try_get_image_path,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_TEST_URL = "https://cdn.example.com/games/440/header.jpg"
_EXPECTED_HASH = hashlib.sha256(_TEST_URL.encode()).hexdigest()


def _response(*chunks: bytes) -> MagicMock:
    """Return a fake response whose body consists of ``chunks``."""
    response = MagicMock()
    response.__enter__.return_value = response
    response.iter_content.return_value = iter(chunks)
    return response


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestGetImagePathHashStability:
    """The filename component must be stable across process restarts."""

    def test_hash_is_sha256_of_url(self, app: Flask) -> None:
        """Returned path must end with the SHA-256 hex digest of the URL.

        This directly guards against regression to Python's built-in
        ``hash()``, which is randomised per-process and would cause every
        server restart to generate a different filename.
        """
        with app.test_request_context("/"):
            with patch("os.path.exists", return_value=True):
                path = get_image_path(_TEST_URL)

        assert path.endswith(_EXPECTED_HASH), (
            f"Expected path to end with SHA-256 digest '{_EXPECTED_HASH}', "
            f"got '{path}'"
        )

    def test_same_url_always_returns_same_path(self, app: Flask) -> None:
        """Calling get_image_path twice with the same URL returns the same path."""
        with app.test_request_context("/"):
            with patch("os.path.exists", return_value=True):
                path_a = get_image_path(_TEST_URL)
                path_b = get_image_path(_TEST_URL)

        assert path_a == path_b

    def test_different_urls_return_different_paths(self, app: Flask) -> None:
        """Different URLs must map to different local paths."""
        url_a = "https://cdn.example.com/icon_a.jpg"
        url_b = "https://cdn.example.com/icon_b.jpg"

        with app.test_request_context("/"):
            with patch("os.path.exists", return_value=True):
                path_a = get_image_path(url_a)
                path_b = get_image_path(url_b)

        assert path_a != path_b


class TestGetImagePathIsRelative:
    """The path must not depend on the client-controlled ``Host`` header."""

    @pytest.mark.parametrize("host", ["localhost", "evil.example"])
    def test_host_header_is_not_used(self, app: Flask, host: str) -> None:
        """The same relative path is returned whatever host was requested."""
        with app.test_request_context("/", base_url=f"http://{host}"):
            with patch("os.path.exists", return_value=True):
                path = get_image_path(_TEST_URL)

        assert path == f"/static/img/{_EXPECTED_HASH}"


class TestGetImagePathCacheHit:
    """When the cached file already exists no network call is made."""

    def test_no_http_request_when_file_cached(self, app: Flask) -> None:
        """``requests.get`` must not be called if the image file exists on disk."""
        with app.test_request_context("/"):
            with (
                patch("os.path.exists", return_value=True),
                patch("requests.get") as mock_get,
            ):
                get_image_path(_TEST_URL)

        mock_get.assert_not_called()


class TestGetImagePathCacheMiss:
    """When the cached file is absent a background download is requested."""

    @pytest.fixture(autouse=True)
    def _isolated(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, app: Flask
    ) -> Generator[None, None, None]:
        """Use an empty cache directory and no memory of past requests."""
        monkeypatch.setattr(image_cache, "IMAGE_CACHE_DIR", str(tmp_path / "i"))
        monkeypatch.setattr(image_cache, "_requested", {})
        monkeypatch.setattr(image_cache, "_notify_compressor", MagicMock())
        with app.test_request_context("/"):
            yield

    def _cached_files(self) -> dict[str, bytes]:
        """Return the names and contents of all files in the cache."""
        directory = Path(image_cache.IMAGE_CACHE_DIR)
        if not directory.exists():
            return {}
        return {p.name: p.read_bytes() for p in directory.iterdir()}

    def test_image_is_downloaded(self) -> None:
        """The image is saved under its name and sent to the compressor."""
        with patch("requests.get", return_value=_response(b"ab", b"cd")) as get:
            path = get_image_path(_TEST_URL)
            image_cache._downloads.join()

        assert path == f"/static/img/{_EXPECTED_HASH}"
        assert get.call_args.args == (_TEST_URL,)
        assert self._cached_files() == {_EXPECTED_HASH: b"abcd"}
        image_cache._notify_compressor.assert_called_once()

    def test_failed_download_is_not_cached(self) -> None:
        """Regression test: a failure left an empty file behind for good."""
        broken = _response()
        broken.iter_content.side_effect = requests.ConnectionError
        missing = _response(b"<h1>Not Found</h1>")
        missing.raise_for_status.side_effect = requests.HTTPError

        for response in (broken, missing, requests.ConnectTimeout()):
            image_cache._requested.clear()
            with patch("requests.get", side_effect=[response]):
                get_image_path(_TEST_URL)
                image_cache._downloads.join()
            assert self._cached_files() == {}

    def test_failure_keeps_another_workers_image(self) -> None:
        """A failed download must not delete one that finished meanwhile."""
        target = Path(image_cache.IMAGE_CACHE_DIR) / _EXPECTED_HASH

        def finish_elsewhere(*_args, **_kwargs) -> None:
            """Let another worker save the image, then fail."""
            target.write_bytes(b"img")
            raise requests.ConnectTimeout

        with patch("requests.get", side_effect=finish_elsewhere):
            get_image_path(_TEST_URL)
            image_cache._downloads.join()

        assert self._cached_files() == {_EXPECTED_HASH: b"img"}

    def test_failed_download_is_retried_later(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Page views do not repeat a failed download until some time later."""
        now = 1000.0
        monkeypatch.setattr(
            image_cache, "time", SimpleNamespace(monotonic=lambda: now)
        )
        with patch("requests.get", side_effect=requests.ConnectionError) as get:
            for _ in range(5):
                get_image_path(_TEST_URL)
                image_cache._downloads.join()
            assert get.call_count == 1

            now += image_cache.RETRY_AFTER
            get_image_path(_TEST_URL)
            image_cache._downloads.join()
            assert get.call_count == 2


class TestServerOutage:
    """Immediate downloads leave a server alone that cannot be reached."""

    OTHER_IMAGE = "https://cdn.example.com/other.jpg"
    OTHER_SERVER = "https://img.example.org/icon.jpg"

    @pytest.fixture(autouse=True)
    def _isolated(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Use an empty cache, no memory of failures and a clock to set."""
        self.now = 1000.0
        monkeypatch.setattr(image_cache, "IMAGE_CACHE_DIR", str(tmp_path))
        monkeypatch.setattr(image_cache, "_failed", {})
        monkeypatch.setattr(image_cache, "_unreachable", {})
        monkeypatch.setattr(image_cache, "_notify_compressor", MagicMock())
        monkeypatch.setattr(
            image_cache, "time", SimpleNamespace(monotonic=lambda: self.now)
        )

    @pytest.mark.parametrize(
        "error",
        [
            requests.ConnectTimeout,
            requests.ReadTimeout,
            requests.ConnectionError,
        ],
    )
    def test_server_is_skipped_for_a_while(
        self, error: type[requests.RequestException]
    ) -> None:
        """None of its images are requested until the pause is over."""
        with patch("requests.get", side_effect=error) as get:
            assert fetch_image(_TEST_URL) is False
            assert check_image(self.OTHER_IMAGE) is False
            assert fetch_image(self.OTHER_IMAGE) is False
            assert get.call_count == 1
            assert check_image(self.OTHER_SERVER) is None

        self.now += image_cache.OUTAGE_PAUSE
        with patch("requests.get", return_value=_response(b"img")) as get:
            assert check_image(_TEST_URL) is None
            assert fetch_image(_TEST_URL) is True
            assert check_image(_TEST_URL) is True

    def test_missing_image_does_not_affect_others(self) -> None:
        """An answer such as 404 only concerns the requested image."""
        missing = _response()
        missing.raise_for_status.side_effect = requests.HTTPError
        with patch("requests.get", return_value=missing):
            assert fetch_image(_TEST_URL) is False
        assert check_image(_TEST_URL) is False
        assert check_image(self.OTHER_IMAGE) is None

    def test_page_does_not_wait_for_the_usual_timeout(self) -> None:
        """Immediate downloads give up sooner than background ones."""
        with patch("requests.get", return_value=_response(b"img")) as get:
            fetch_image(_TEST_URL)
        assert get.call_args.kwargs["timeout"] == image_cache.FETCH_TIMEOUT


class TestNotifyCompressor:
    """The compressor is told about new images, but not required."""

    def test_sends_path(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The path is sent as a line of text to port 9800."""
        monkeypatch.delenv("COMPRESSOR_PORT", raising=False)
        with patch("socket.create_connection") as connect:
            image_cache._notify_compressor("/some/path")

        assert connect.call_args.args[0] == ("localhost", 9800)
        sock = connect.return_value.__enter__.return_value
        sock.sendall.assert_called_once_with(b"/some/path\n")

    @pytest.mark.parametrize("value, port", [("9801", 9801), ("", 9800)])
    def test_port_is_configurable(
        self, monkeypatch: pytest.MonkeyPatch, value: str, port: int
    ) -> None:
        """COMPRESSOR_PORT changes the port, unless it is empty."""
        monkeypatch.setenv("COMPRESSOR_PORT", value)
        with patch("socket.create_connection") as connect:
            image_cache._notify_compressor("/some/path")

        assert connect.call_args.args[0] == ("localhost", port)

    def test_invalid_port_is_ignored(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A mistake in the setting must not break pages."""
        monkeypatch.setenv("COMPRESSOR_PORT", "not-a-port")
        image_cache._notify_compressor("/some/path")

    def test_unreachable_compressor_is_ignored(self) -> None:
        """Regression test: images failed while the compressor was down."""
        with patch("socket.create_connection", side_effect=OSError):
            image_cache._notify_compressor("/some/path")


class TestTryGetImagePath:
    """Tests for :func:`try_get_image_path`."""

    def test_try_get_image_path(self) -> None:
        """Missing URLs and failures should both give ``None``."""
        target = "src.helpers.image_cache.get_image_path"
        with patch(target, return_value="/img") as get_path:
            assert try_get_image_path(_TEST_URL) == "/img"
            assert try_get_image_path("") is None
            assert try_get_image_path(None) is None
            get_path.side_effect = PermissionError
            assert try_get_image_path(_TEST_URL) is None
