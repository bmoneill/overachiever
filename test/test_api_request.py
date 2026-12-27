"""Tests for :mod:`src.api.api_request`.

Covers :func:`make_request` (caching behaviour, cache expiry, non-200
passthrough, and delegation to ``requests.request``).  The cache itself is
covered by ``test_response_cache.py``.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import requests
from http_fakes import make_response

from src.api.api_request import (
    API_CACHE_EXPIRY,
    ERROR_CACHE_EXPIRY,
    TIMEOUT,
    make_request,
)

pytestmark = pytest.mark.usefixtures("db_session")


# ===================================================================
# make_request — basic behaviour
# ===================================================================


class TestMakeRequestBasic:
    """Tests for :func:`make_request` basic / happy-path behaviour."""

    @patch("src.api.api_request.requests.request")
    def test_delegates_to_requests(self, mock_request: MagicMock) -> None:
        """Should call ``requests.request`` with the right arguments."""
        fake_resp = make_response(200)
        mock_request.return_value = fake_resp

        result = make_request(
            "https://api.example.com/data",
            method="GET",
            headers={"X-Token": "abc"},
            params={"q": "test"},
        )

        mock_request.assert_called_once_with(
            "GET",
            "https://api.example.com/data",
            headers={"X-Token": "abc"},
            params={"q": "test"},
            timeout=TIMEOUT,
        )
        assert result is fake_resp

    @patch("src.api.api_request.requests.request")
    def test_default_method_is_get(self, mock_request: MagicMock) -> None:
        """When no method is specified, default should be ``GET``."""
        mock_request.return_value = make_response(200)
        make_request("https://api.example.com")
        args, _kwargs = mock_request.call_args
        assert args[0] == "GET"

    @patch("src.api.api_request.requests.request")
    def test_returns_response_object(self, mock_request: MagicMock) -> None:
        """Should return the ``requests.Response`` from the underlying call."""
        fake_resp = make_response(200, {"ok": True})
        mock_request.return_value = fake_resp

        result = make_request("https://api.example.com")
        assert result.status_code == 200
        assert result.json() == {"ok": True}


# ===================================================================
# make_request — caching
# ===================================================================


class TestMakeRequestCaching:
    """Tests for the caching done by :func:`make_request`."""

    @patch("src.api.api_request.requests.request")
    def test_second_call_returns_cached(self, mock_request: MagicMock) -> None:
        """A second identical request should return the cached response
        without issuing another HTTP call."""
        fake_resp = make_response(200, {"cached": True})
        mock_request.return_value = fake_resp

        url = "https://api.example.com/cached"
        first = make_request(url, params={"a": "1"})
        second = make_request(url, params={"a": "1"})

        assert first.json() == second.json() == {"cached": True}
        assert mock_request.call_count == 1

    @patch("src.api.api_request.requests.request")
    def test_different_params_not_cached(self, mock_request: MagicMock) -> None:
        """Requests with different params should NOT share a cache entry."""
        fake_resp_a = make_response(200, {"v": "a"})
        fake_resp_b = make_response(200, {"v": "b"})
        mock_request.side_effect = [fake_resp_a, fake_resp_b]

        url = "https://api.example.com"
        first = make_request(url, params={"x": "1"})
        second = make_request(url, params={"x": "2"})

        assert mock_request.call_count == 2
        assert (first.json(), second.json()) == ({"v": "a"}, {"v": "b"})

    @patch("src.api.api_request.requests.request")
    @patch("src.api.response_cache.time.time")
    def test_errors_are_cached_briefly(
        self, mock_time: MagicMock, mock_request: MagicMock
    ) -> None:
        """Regression test: every page view repeated failing requests."""
        mock_request.side_effect = [
            make_response(429),
            make_response(200),
        ]
        url = "https://api.example.com/fail"

        mock_time.return_value = 1000.0
        assert [make_request(url).status_code for _ in range(5)] == [429] * 5
        assert mock_request.call_count == 1

        mock_time.return_value += ERROR_CACHE_EXPIRY + 1
        assert make_request(url).status_code == 200

    @patch("src.api.api_request.requests.request")
    def test_connection_errors_are_cached(
        self, mock_request: MagicMock
    ) -> None:
        """Waiting for a timeout once per minute is enough."""
        mock_request.side_effect = requests.ReadTimeout

        for _ in range(3):
            with pytest.raises(requests.RequestException):
                make_request("https://api.example.com/down")

        assert mock_request.call_count == 1

    @patch("src.api.api_request.requests.request")
    def test_fresh_bypasses_and_updates_the_cache(
        self, mock_request: MagicMock
    ) -> None:
        """``fresh`` fetches a new response, which is then cached."""
        old = make_response(200, {"v": "old"})
        new = make_response(200, {"v": "new"})
        mock_request.side_effect = [old, new]
        url = "https://api.example.com/fresh"

        assert make_request(url).json() == {"v": "old"}
        assert make_request(url, fresh=True) is new
        assert make_request(url).json() == {"v": "new"}

    @patch("src.api.api_request.requests.request")
    def test_before_send_only_runs_for_actual_requests(
        self, mock_request: MagicMock
    ) -> None:
        """Cached responses are free, and refused requests are not sent."""
        mock_request.return_value = make_response(200)
        before_send = MagicMock()
        url = "https://api.example.com/hook"

        make_request(url, before_send=before_send)
        make_request(url, before_send=before_send)
        before_send.assert_called_once_with()

        before_send.side_effect = RuntimeError
        with pytest.raises(RuntimeError):
            make_request(url + "2", before_send=before_send)
        assert mock_request.call_count == 1

    @patch("src.api.api_request.requests.request")
    @patch("src.api.response_cache.time.time")
    def test_cache_expiry(
        self, mock_time: MagicMock, mock_request: MagicMock
    ) -> None:
        """Cached entries older than ``API_CACHE_EXPIRY`` should be evicted."""
        resp_old = make_response(200, {"v": "old"})
        resp_new = make_response(200, {"v": "new"})
        mock_request.side_effect = [resp_old, resp_new]

        # First call at t=1000
        mock_time.return_value = 1000.0
        url = "https://api.example.com/expiry"
        make_request(url)
        assert mock_request.call_count == 1

        # Second call just before expiry — should still be cached
        mock_time.return_value = 1000.0 + API_CACHE_EXPIRY - 1
        make_request(url)
        assert mock_request.call_count == 1

        # Third call after expiry — should fetch again
        mock_time.return_value = 1000.0 + API_CACHE_EXPIRY + 1
        result = make_request(url)
        assert mock_request.call_count == 2
        assert result.json() == {"v": "new"}


# ===================================================================
# make_request — non-200 passthrough
# ===================================================================


class TestMakeRequestNon200:
    """Verify that non-200 responses are returned directly (not raised)."""

    @patch("src.api.api_request.requests.request")
    def test_returns_404(self, mock_request: MagicMock) -> None:
        """A 404 should be returned as-is, not raise."""
        mock_request.return_value = make_response(404)
        result = make_request("https://api.example.com/missing")
        assert result.status_code == 404

    @patch("src.api.api_request.requests.request")
    def test_returns_500(self, mock_request: MagicMock) -> None:
        """A 500 should be returned as-is, not raise."""
        mock_request.return_value = make_response(500)
        result = make_request("https://api.example.com/error")
        assert result.status_code == 500

    @patch("src.api.api_request.requests.request")
    def test_returns_403(self, mock_request: MagicMock) -> None:
        """A 403 should be returned as-is, not raise."""
        mock_request.return_value = make_response(403)
        result = make_request("https://api.example.com/forbidden")
        assert result.status_code == 403
