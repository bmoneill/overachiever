"""Tests for :mod:`src.helpers.redirects`."""

from __future__ import annotations

import pytest

from src.helpers.redirects import local_path_or


@pytest.mark.parametrize(
    "target",
    ["/", "/settings", "/games/a b/steam/4?x=1&y=//z#top", "/profile/é"],
)
def test_local_paths_are_kept(target: str) -> None:
    """Paths on this website are safe."""
    assert local_path_or(target, "/default") == target


@pytest.mark.parametrize(
    "target",
    [
        None,
        "",
        "settings",
        "https://evil.example/",
        "//evil.example/",
        "///evil.example/",
        "/\\evil.example/",
        "\\\\evil.example/",
        "/\t/evil.example/",
        "\t//evil.example/",
        " //evil.example/",
        "/settings\r\nX-Header: 1",
        "javascript:alert(1)",
        "http:evil.example",
    ],
)
def test_other_addresses_are_replaced(target: str | None) -> None:
    """Everything browsers may take for another website is refused."""
    assert local_path_or(target, "/default") == "/default"
