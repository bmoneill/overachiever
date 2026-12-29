"""The current time as the database stores it."""

from __future__ import annotations

from datetime import datetime, timezone


def utc_now() -> datetime:
    """Return the current UTC time without a time zone, as SQLite stores it."""
    return datetime.now(timezone.utc).replace(tzinfo=None)
