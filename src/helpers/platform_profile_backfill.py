"""Storing the profiles of accounts that were linked before."""

from __future__ import annotations

from dataclasses import dataclass

from ..models.platform_profile import PlatformProfile
from ..models.user import User
from .platform_profiles import ACCOUNT_COLUMNS, save_profile

# Failures in a row after which a platform is given up on, since its API is
# then most likely unavailable or out of requests.
MAX_FAILURES = 3


@dataclass
class BackfillResult:
    """How many profiles were stored and how many could not be fetched."""

    saved: int = 0
    failed: int = 0


def backfill_platform_profiles() -> BackfillResult:
    """
    Store the profile of every linked account that has no picture stored.

    Run it again later to retry the ones that failed.
    """
    complete = {
        (row.user_id, row.platform, row.account_id)
        for row in PlatformProfile.query.filter(
            PlatformProfile.avatar_url != ""
        )
    }
    result = BackfillResult()
    for platform, column in ACCOUNT_COLUMNS.items():
        failures = 0
        users = User.query.filter(getattr(User, column).isnot(None))
        for user in users.order_by(User.id):
            if (user.id, platform, getattr(user, column)) in complete:
                continue
            if save_profile(user, platform):
                result.saved += 1
                failures = 0
                continue
            result.failed += 1
            failures += 1
            if failures == MAX_FAILURES:
                break
    return result
