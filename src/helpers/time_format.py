"""Helpers for showing timestamps to people."""

from __future__ import annotations

from datetime import datetime, timezone

_MINUTE = 60
_HOUR = 60 * _MINUTE
_DAY = 24 * _HOUR
_MAX_RELATIVE_DAYS = 30

# Platforms report unknown unlock times as dates such as 0001-01-01.
EARLIEST_REAL_UNLOCK = "1970-01-02"


def known_unlock_time(timestamp: str | None) -> str | None:
    """Return *timestamp*, or ``None`` if it stands for an unknown time."""
    if not timestamp or timestamp < EARLIEST_REAL_UNLOCK:
        return None
    return timestamp


def _plural(count: int, unit: str) -> str:
    """Return *count* and *unit* as an "ago" phrase (``"2 days ago"``)."""
    return f"{count} {unit}{'' if count == 1 else 's'} ago"


def time_ago(timestamp: str, now: datetime | None = None) -> str:
    """Describe an ISO-8601 *timestamp* relative to *now*.

    Args:
        timestamp: ISO-8601 string.  Treated as UTC when it has no offset.
        now: Moment to compare with.  Defaults to the current time.

    Returns:
        A phrase such as ``"3 hours ago"``, a date such as
        ``"Jul 18, 2025"`` once more than 30 days have passed, or the first
        ten characters of *timestamp* if it cannot be parsed.
    """
    try:
        moment = datetime.fromisoformat(timestamp)
    except ValueError:
        return timestamp[:10]

    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    if now is None:
        now = datetime.now(timezone.utc)

    seconds = int((now - moment).total_seconds())
    if seconds < _MINUTE:
        return "just now"
    if seconds < _HOUR:
        return _plural(seconds // _MINUTE, "minute")
    if seconds < _DAY:
        return _plural(seconds // _HOUR, "hour")
    if seconds <= _MAX_RELATIVE_DAYS * _DAY:
        return _plural(seconds // _DAY, "day")
    return f"{moment:%b} {moment.day}, {moment.year}"
