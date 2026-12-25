"""Validation helpers for user-supplied URLs."""

from urllib.parse import urlsplit

ALLOWED_SCHEMES = frozenset({"http", "https"})


def is_http_url(url: str) -> bool:
    """Check whether a URL is an absolute HTTP or HTTPS URL.

    This validates the form of the URL only. It does not check which
    address the host resolves to.

    Args:
        url: The URL to check.

    Returns:
        True if the URL has an http(s) scheme and a host, otherwise False.
    """
    try:
        parts = urlsplit(url)
        return parts.scheme in ALLOWED_SCHEMES and bool(parts.hostname)
    except ValueError:
        return False
