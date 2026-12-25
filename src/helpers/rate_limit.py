"""
Rate limiting shared by all worker processes.

Uses fixed windows, so up to twice the limit can pass in a period that spans
two windows.
"""

from __future__ import annotations

import time

from sqlalchemy import delete
from sqlalchemy.dialects.sqlite import insert

from ..models import db
from ..models.rate_limit_counter import RateLimitCounter

HOUR: int = 60 * 60


def allow(key: str, limit: int, window: int = HOUR) -> bool:
    """
    Count one use of ``key`` and return whether it is within the limit.

    The counter is written in a transaction of its own.  Do not call this while
    the current session has uncommitted changes: SQLite allows one writer at a
    time, so the two would wait for each other.

    :param key: What is being limited, e.g. ``"email:someone@example.com"``.
    :param limit: How many uses are allowed per window.
    :param window: Length of the window in seconds.
    :return: ``True`` if this use is allowed.
    """
    now = int(time.time())
    window_start = now - now % window
    statement = (
        insert(RateLimitCounter)
        .values(
            key=key,
            window_start=window_start,
            expires_at=window_start + window,
            count=1,
        )
        .on_conflict_do_update(
            index_elements=["key", "window_start"],
            set_={"count": RateLimitCounter.count + 1},
        )
        .returning(RateLimitCounter.count)
    )
    with db.engine.begin() as connection:
        count = connection.execute(statement).scalar_one()
        if count == 1:
            connection.execute(
                delete(RateLimitCounter).where(
                    RateLimitCounter.expires_at <= now
                )
            )
    return count <= limit
