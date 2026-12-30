"""Storing the profiles of accounts that were linked before."""

from __future__ import annotations

from dataclasses import dataclass

from ..models.platform_profile import PlatformProfile
from ..models.user import User
from .platform import ACCOUNT_COLUMNS
from .platform_profiles import save_profile


@dataclass
class BackfillResult:
    """How many profiles were stored and how many could not be fetched."""

    saved: int = 0
    failed: int = 0


def backfill_platform_profiles() -> BackfillResult:
    """
    Store the profile of every linked account that has not been fetched.

    A failure does not stop the run, since it may only concern one account.
    Run it again later to retry the ones that failed.
    """
    complete = {
        (row.user_id, row.platform, row.account_id)
        for row in PlatformProfile.query.filter_by(fetched=True)
    }
    result = BackfillResult()
    for platform, column in ACCOUNT_COLUMNS.items():
        users = User.query.filter(getattr(User, column).isnot(None))
        for user in users.order_by(User.id):
            if (user.id, platform, getattr(user, column)) in complete:
                continue
            if save_profile(user, platform):
                result.saved += 1
            else:
                result.failed += 1
    return result
