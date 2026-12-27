"""IDs for new users."""

from __future__ import annotations

import secrets

# Above every ID that was counted up from 1, as users used to be numbered.
_MIN_ID: int = 2**32
# JavaScript cannot represent all integers above this.
_MAX_ID: int = 2**53


def new_user_id() -> int:
    """
    Return a random ID that no user has, or ever had.

    SQLite would otherwise give the ID of a deleted user to the next one who
    signs up.  Whatever still refers to the deleted user, such as a login made
    at the same moment or a cookie in another browser, would then belong to a
    stranger.
    """
    return _MIN_ID + secrets.randbelow(_MAX_ID - _MIN_ID)
