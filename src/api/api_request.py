"""Cached HTTP requests to the platform APIs."""

from typing import Callable

import requests

from .response_cache import build_cache_key, load, store

API_CACHE_EXPIRY = 60 * 60  # 1 hour
ERROR_CACHE_EXPIRY = 60  # 1 minute
TIMEOUT = 15


def make_request(
    url: str,
    method: str = "GET",
    headers: dict | None = None,
    params: dict | None = None,
    *,
    before_send: Callable[[], None] | None = None,
    fresh: bool = False,
    is_failure: Callable[[requests.Response], bool] | None = None,
) -> requests.Response:
    """
    Make a request to the given URL, using the given method and headers.
    If the response is cached, return the cached response.  All worker processes
    share the cache.  A cached response only has a status and a body.

    Failures are cached as well, but only for a short time.  Otherwise every
    page view would repeat a request that is known to fail.

    :param before_send: Called when a request is about to be sent, but not if
        the cache has the answer.  May raise to prevent the request.
    :param fresh: Send the request even if the response is cached.
    :param is_failure: Tells whether a response with status 200 is a failure
        nonetheless, so that it is only cached for a short time.
    :raises requests.RequestException: If no response was received.
    """
    cache_key = build_cache_key(url, params)
    entry = None if fresh else load(cache_key)
    if entry:
        if entry.response is None:
            raise requests.ConnectionError("The request failed recently.")
        return entry.response

    if before_send:
        before_send()
    try:
        response = requests.request(
            method, url, headers=headers, params=params, timeout=TIMEOUT
        )
    except requests.RequestException:
        store(cache_key, None, ERROR_CACHE_EXPIRY)
        raise

    succeeded = response.status_code == 200 and not (
        is_failure and is_failure(response)
    )
    store(
        cache_key,
        response,
        API_CACHE_EXPIRY if succeeded else ERROR_CACHE_EXPIRY,
    )
    return response
