"""
Hourly budgets for requests to the platform APIs.

The API keys have limited quotas that all visitors share.  Anonymous visitors
as a group, and every logged-in user, may use only a third of the budget each.
No one can then stop the site from working for others by using it all up.
Requests answered from the cache are free.
"""

from __future__ import annotations

import os

from flask import has_request_context
from flask_login import current_user

from ..helpers.rate_limit import allow
from .achievement_api import AchievementAPIError

# The free OpenXBL plan allows 150 requests per hour.
OPENXBL_HOURLY_LIMIT: int = int(os.environ.get("OPENXBL_HOURLY_LIMIT", "150"))
# Steam allows 100,000 requests per day.
STEAM_HOURLY_LIMIT: int = int(os.environ.get("STEAM_HOURLY_LIMIT", "4000"))

_SHARE_DIVISOR = 3


class QuotaExceededError(AchievementAPIError):
    """Raised instead of sending a request that is over budget."""


def spend_quota(service: str, hourly_limit: int) -> None:
    """
    Account for one request to ``service`` made for the current visitor.

    :param service: Name of the API, used to keep the budgets apart.
    :param hourly_limit: Total number of requests allowed per hour.
    :raises QuotaExceededError: If the request must not be sent.
    """
    if has_request_context() and current_user.is_authenticated:
        caller = f"user:{current_user.id}"
    else:
        caller = "anonymous"

    share = max(1, hourly_limit // _SHARE_DIVISOR)
    # The caller's share comes first, so that refused requests do not count
    # towards the budget of everyone else.
    if not (
        allow(f"api:{service}:{caller}", share)
        and allow(f"api:{service}", hourly_limit)
    ):
        raise QuotaExceededError("Too many requests. Please try again later.")
