"""Tests for the limits of :mod:`src.helpers.guide_metadata`."""

from __future__ import annotations

import threading
import time
from typing import Iterator
from unittest.mock import patch

import pytest

from src.helpers import guide_metadata
from src.helpers.guide_metadata import MAX_FETCHES, fetch_url_metadata

URL = "https://example.com/"


@pytest.fixture()
def slow_site() -> Iterator[threading.Event]:
    """Make every fetch wait until the event is set."""
    answer = threading.Event()

    def fetch(_url: str) -> str:
        """Return the page once the website answers."""
        answer.wait(10)
        return "<title>Slow</title>"

    slots = threading.BoundedSemaphore(MAX_FETCHES)
    with (
        patch.object(guide_metadata, "fetch_public_text", side_effect=fetch),
        patch.object(guide_metadata, "_slots", slots),
    ):
        yield answer
        answer.set()
        # Wait until all fetches are over, as they use what is patched.
        for _ in range(MAX_FETCHES):
            assert slots.acquire(timeout=10)


def test_waits_for_a_limited_time(slow_site: threading.Event) -> None:
    """The deadline of the fetch does not cover looking up the host name."""
    start = time.monotonic()
    with patch.object(guide_metadata, "MAX_WAIT", 0.1):
        assert fetch_url_metadata(URL) == (None, None)
    assert time.monotonic() - start < 2


def test_slow_sites_do_not_use_up_all_threads(
    slow_site: threading.Event,
) -> None:
    """Regression test: every request thread could be waiting for one.

    Fetches count until they are over, even if nobody waits for them anymore.
    """
    with patch.object(guide_metadata, "MAX_WAIT", 0.1):
        for _ in range(MAX_FETCHES):
            fetch_url_metadata(URL)

    start = time.monotonic()
    assert fetch_url_metadata(URL) == (None, None)
    assert time.monotonic() - start < 1
    assert guide_metadata.fetch_public_text.call_count == MAX_FETCHES


def test_slots_are_given_back() -> None:
    """Failed fetches do not use them up."""
    with patch.object(guide_metadata, "fetch_public_text", side_effect=OSError):
        for _ in range(MAX_FETCHES + 1):
            assert fetch_url_metadata(URL) == (None, None)
    with patch.object(
        guide_metadata, "fetch_public_text", return_value="<title>A\n b</title>"
    ):
        assert fetch_url_metadata(URL) == ("A b", None)
