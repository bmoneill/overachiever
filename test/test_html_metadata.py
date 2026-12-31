"""Tests for :mod:`src.helpers.html_metadata`."""

from __future__ import annotations

import time
import tracemalloc

import pytest

from src.helpers.html_metadata import parse_metadata


def test_open_graph_tags_are_preferred() -> None:
    """They win over the title and description wherever they are."""
    html = (
        "<title>Tab</title><meta name='description' content='Plain'>"
        "<meta property='og:title' content='Shared &amp;amp; liked'/>"
        "<meta property='og:description' content=' Two\n lines '>"
    )

    assert parse_metadata(html) == ("Shared & liked", "Two lines")


def test_fallbacks() -> None:
    """Only the first title counts, and it may hold entities and brackets."""
    html = (
        "<title>A &lt; B <3</title><svg><title>Icon</title></svg>"
        "<meta name='description' content='Plain'>"
    )

    assert parse_metadata(html) == ("A < B <3", "Plain")


def test_nothing_to_find() -> None:
    """Empty tags and pages give no text."""
    assert parse_metadata("<title> </title><meta content='x'>") == (None, None)
    assert parse_metadata("") == (None, None)


def test_tags_far_down_a_large_page() -> None:
    """Some sites put them after a lot of scripts."""
    html = f"<script>{'x' * 700_000}</script><title>Late</title>"

    assert parse_metadata(html) == ("Late", None)


def test_time_limit() -> None:
    """Reading stops, and what was found until then is returned."""
    html = "<title>Early</title>" + "<a></a>" * 100_000 + "<meta "
    html += "property='og:title' content='Late'>"

    assert parse_metadata(html, timeout=0) == ("Early", None)


@pytest.mark.parametrize(
    "piece", ["<a>", "<a b=c ", "<!--", "</", "<![", "&", "<title>"]
)
def test_hostile_page_is_cheap(piece: str) -> None:
    """Regression test: 1 MB took seconds of CPU and hundreds of MB."""
    html = piece * (1024 * 1024 // len(piece))

    tracemalloc.start()
    parse_metadata(html, timeout=60)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    start = time.process_time()
    parse_metadata(html)

    assert time.process_time() - start < 2.5
    assert peak < 20 * 1024 * 1024
