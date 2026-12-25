"""Tests for :mod:`src.helpers.url_validation`."""

from __future__ import annotations

import pytest

from src.helpers.url_validation import is_http_url


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com",
        "https://example.com/guide?id=1#top",
        "HTTPS://EXAMPLE.COM/guide",
    ],
)
def test_accepts_http_urls(url: str) -> None:
    """Absolute http and https URLs are accepted."""
    assert is_http_url(url) is True


@pytest.mark.parametrize(
    "url",
    [
        "",
        "javascript:alert(1)",
        "JavaScript://example.com/%0Aalert(1)",
        "data:text/html,<script>alert(1)</script>",
        "file:///etc/passwd",
        "ftp://example.com/guide",
        "example.com/guide",
        "//example.com/guide",
        "http://",
        "http://:80/guide",
        "http://[invalid",
    ],
)
def test_rejects_other_urls(url: str) -> None:
    """Other schemes, relative URLs and malformed URLs are rejected."""
    assert is_http_url(url) is False
