"""Recognise OpenXBL's rate-limit notice.

OpenXBL does not answer a rate-limited request with an error status.  It sends
status 200 and, in place of the data, a body such as::

    {"version": 1, "currentRequests": 64, "maxRequests": 60,
     "periodInSeconds": 300, "limitType": "Rate"}
"""

import requests

_NOTICE_KEYS = frozenset({"currentRequests", "maxRequests", "limitType"})


def is_rate_limit_notice(response: requests.Response) -> bool:
    """Return whether ``response`` is a rate-limit notice instead of data."""
    try:
        data = response.json()
    except ValueError:
        return False
    return isinstance(data, dict) and _NOTICE_KEYS <= data.keys()
