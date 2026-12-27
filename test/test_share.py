"""Tests for :mod:`src.helpers.share`."""

from __future__ import annotations

from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import pytest
from flask import Flask

from src.helpers.share import (
    X_TEXT_LIMIT,
    achievement_post_text,
    build_share_links,
    completion_percentage,
    completion_post_text,
    fit_for_x,
    public_url,
)


@pytest.mark.parametrize(
    ("unlocked", "total", "expected"),
    [(0, 10, 0), (36, 48, 75), (199, 200, 99), (48, 48, 100), (1, 0, 0)],
)
def test_completion_percentage(
    unlocked: int, total: int, expected: int
) -> None:
    """Only a completed game reads 100%."""
    assert completion_percentage(unlocked, total) == expected


def test_achievement_text_names_the_platform() -> None:
    """The text names the achievement, game and platform."""
    text = achievement_post_text("Night Owl", "Hades", "steam")

    assert text == "I unlocked the “Night Owl” achievement in Hades on Steam!"


def test_playstation_has_trophies() -> None:
    """PlayStation calls achievements trophies."""
    assert "trophy" in achievement_post_text("Night Owl", "Hades", "psn")
    assert completion_post_text("Hades", "psn", 36, 48) == (
        "I've completed 75% of Hades (36/48 trophies) on PlayStation."
    )


def test_short_text_is_kept() -> None:
    """Text which fits into a post is not changed."""
    assert fit_for_x("a" * X_TEXT_LIMIT) == "a" * X_TEXT_LIMIT


@pytest.mark.parametrize(("character", "kept"), [("a", 254), ("ゲ", 127)])
def test_long_text_is_shortened(character: str, kept: int) -> None:
    """X counts some characters twice, including the ellipsis."""
    assert fit_for_x(character * 300) == character * kept + "…"


def test_share_links_encode_text_and_url() -> None:
    """Special characters do not break out of the query parameters."""
    text = "Tom & Jerry #1 = 100%?"
    page = "https://overachiever.io/share/a%20b/xbox/1"

    links = build_share_links(text, page)

    x_query = parse_qs(urlsplit(links.x_url).query)
    assert x_query == {"text": [text], "url": [page]}
    assert parse_qs(urlsplit(links.facebook_url).query) == {"u": [page]}


def test_public_url_uses_configured_base(route_app: Flask) -> None:
    """``PUBLIC_BASE_URL`` overrides what the request says."""
    env = {"PUBLIC_BASE_URL": "https://example.org/"}
    with patch.dict("os.environ", env), route_app.test_request_context():
        url = public_url("profile", username="alice")

    assert url == "https://example.org/profile/alice"


@pytest.mark.parametrize("value", [None, "", " "])
def test_public_url_defaults_to_localhost(
    value: str | None, route_app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without the setting links point to the local site, not the request."""
    monkeypatch.delenv("PUBLIC_BASE_URL", raising=False)
    if value is not None:
        monkeypatch.setenv("PUBLIC_BASE_URL", value)

    with route_app.test_request_context(base_url="http://other.example"):
        url = public_url("profile", username="alice")

    assert url == "http://localhost:8001/profile/alice"
