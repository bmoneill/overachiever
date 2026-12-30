"""Tests for :mod:`src.helpers.security_headers`."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from flask import Flask

from src import app as src_app
from src.api.steam_openid import STEAM_OPENID_URL
from src.helpers.security_headers import (
    CONTENT_SECURITY_POLICY,
    get_headers,
    get_policy,
    init_app,
)

SRC = Path(__file__).parent.parent / "src"
TEMPLATES = sorted((SRC / "templates").glob("*.html"))


@pytest.mark.parametrize(
    ("path", "host", "status"),
    [
        ("/login", "localhost", 200),
        ("/no-such-page", "localhost", 404),
        ("/static/css/tokens.css", "localhost", 200),
        ("/login", "evil.example", 400),
    ],
)
def test_every_response_has_headers(
    path: str, host: str, status: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Errors and static files have them as well."""
    monkeypatch.setitem(src_app.config, "TRUSTED_HOSTS", ["localhost"])

    response = src_app.test_client().get(path, base_url=f"http://{host}")

    assert response.status_code == status
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"]


def test_policy_is_only_sent_with_pages() -> None:
    """An SVG file could lose its inline styles."""
    client = src_app.test_client()

    page = client.get("/login")
    image = client.get("/static/logo.svg")

    assert page.headers["Content-Security-Policy"] == get_policy()
    assert "Content-Security-Policy" not in image.headers


def test_policy() -> None:
    """Scripts can only be files of this site, and nobody can frame it."""
    policy = get_policy()

    assert policy.startswith("default-src 'self'; ")
    assert "frame-ancestors 'none'" in policy
    assert "script-src" not in policy
    assert "unsafe" not in policy


def test_policy_allows_signing_in_through_steam() -> None:
    """Browsers would otherwise stop the redirect of the form."""
    allowed = CONTENT_SECURITY_POLICY["form-action"]

    assert any(STEAM_OPENID_URL.startswith(f"{host}/") for host in allowed)


def test_routes_can_set_their_own_headers() -> None:
    """A route that needs another policy can send it."""
    app = Flask(__name__)
    init_app(app)
    app.add_url_rule(
        "/", "index", lambda: ("", {"Content-Security-Policy": "sandbox"})
    )

    response = app.test_client().get("/")

    assert response.headers.getlist("Content-Security-Policy") == ["sandbox"]


@pytest.mark.parametrize(
    ("base_url", "expected"),
    [
        (None, False),
        ("", False),
        ("http://example.com", False),
        ("https://example.com", True),
        (" HTTPS://example.com", True),
    ],
)
def test_https_is_only_required_if_configured(
    base_url: str | None, expected: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sites without HTTPS would otherwise become unreachable."""
    monkeypatch.delenv("PUBLIC_BASE_URL", raising=False)
    if base_url is not None:
        monkeypatch.setenv("PUBLIC_BASE_URL", base_url)

    value = get_headers().get("Strict-Transport-Security")

    assert value == ("max-age=15552000" if expected else None)


@pytest.mark.parametrize("template", TEMPLATES, ids=lambda path: path.name)
def test_templates_have_nothing_inline(template: Path) -> None:
    """The policy blocks inline scripts, event handlers and styles.

    Put scripts and styles into files under ``static`` instead.
    """
    html = template.read_text(encoding="utf-8")

    assert re.findall(r"(?i)<script(?![^>]*\ssrc=)[^>]*>|<style", html) == []
    assert re.findall(r"""(?i)\s(?:on[a-z]+|style)=["']""", html) == []
    assert "javascript:" not in html.lower()
