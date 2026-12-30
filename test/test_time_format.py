"""Tests for :mod:`src.helpers.time_format`."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from src.helpers.time_format import known_unlock_time, time_ago

NOW = datetime(2025, 7, 18, 12, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    ("elapsed", "expected"),
    [
        (timedelta(seconds=5), "just now"),
        (timedelta(seconds=-90), "just now"),
        (timedelta(minutes=1), "1 minute ago"),
        (timedelta(minutes=59), "59 minutes ago"),
        (timedelta(hours=1), "1 hour ago"),
        (timedelta(hours=23), "23 hours ago"),
        (timedelta(days=1), "1 day ago"),
        (timedelta(days=30), "30 days ago"),
        (timedelta(days=31), "Jun 17, 2025"),
    ],
)
def test_describes_elapsed_time(elapsed: timedelta, expected: str) -> None:
    """Recent moments are relative; older ones become a date."""
    assert time_ago((NOW - elapsed).isoformat(), now=NOW) == expected


def test_accepts_xbox_timestamps() -> None:
    """Xbox sends seven fractional digits and a trailing Z."""
    assert time_ago("2025-07-18T09:00:00.8100000Z", now=NOW) == "2 hours ago"


def test_treats_naive_timestamps_as_utc() -> None:
    """A timestamp without an offset is read as UTC."""
    assert time_ago("2025-07-18T10:00:00", now=NOW) == "2 hours ago"


def test_falls_back_to_raw_text() -> None:
    """Unparseable values are shown, cut to the length of a date."""
    assert time_ago("not-a-timestamp", now=NOW) == "not-a-time"


@pytest.mark.parametrize(
    ("timestamp", "is_known"),
    [
        ("2025-07-18T09:00:00.8100000Z", True),
        ("2025-07-18T09:00:00+00:00", True),
        ("0001-01-01T00:00:00.0000000Z", False),
        ("1970-01-01T00:00:01+00:00", False),
        ("", False),
        (None, False),
    ],
)
def test_made_up_unlock_times(timestamp: str | None, is_known: bool) -> None:
    """Platforms send such dates if they do not know the time."""
    assert known_unlock_time(timestamp) == (timestamp if is_known else None)
