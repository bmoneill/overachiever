"""Cached HTTP requests to the platform APIs."""

import time
from collections import OrderedDict
from threading import Lock
from typing import Any, Callable

import requests

API_CACHE_EXPIRY = 60 * 60  # 1 hour
ERROR_CACHE_EXPIRY = 60  # 1 minute
MAX_CACHE_ENTRIES = 500
API_CACHE: OrderedDict[str, dict[str, Any]] = OrderedDict()
TIMEOUT = 15

_cache_lock = Lock()


def _build_cache_key(url: str, params: dict | None = None) -> str:
    """
    Build a cache key for the given URL and parameters.
    """
    return f"{url}{params}"


def _load(key: str) -> dict[str, Any] | None:
    """Return the cache entry for ``key`` unless it is missing or expired."""
    with _cache_lock:
        entry = API_CACHE.get(key)
        if entry and time.time() - entry["time"] > entry["expiry"]:
            del API_CACHE[key]
            return None
        return entry


def _store(key: str, response: requests.Response | None, expiry: int) -> None:
    """Cache ``response``, dropping the oldest entries if there are too many.

    ``None`` stands for a request that failed without any response.
    """
    with _cache_lock:
        API_CACHE[key] = {
            "response": response,
            "time": time.time(),
            "expiry": expiry,
        }
        API_CACHE.move_to_end(key)
        while len(API_CACHE) > MAX_CACHE_ENTRIES:
            API_CACHE.popitem(last=False)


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
    If the response is cached, return the cached response.

    Failures are cached as well, but only for a short time.  Otherwise every
    page view would repeat a request that is known to fail.

    :param before_send: Called when a request is about to be sent, but not if
        the cache has the answer.  May raise to prevent the request.
    :param fresh: Send the request even if the response is cached.
    :param is_failure: Tells whether a response with status 200 is a failure
        nonetheless, so that it is only cached for a short time.
    :raises requests.RequestException: If no response was received.
    """
    cache_key = _build_cache_key(url, params)
    entry = None if fresh else _load(cache_key)
    if entry:
        if entry["response"] is None:
            raise requests.ConnectionError("The request failed recently.")
        return entry["response"]

    if before_send:
        before_send()
    try:
        response = requests.request(
            method, url, headers=headers, params=params, timeout=TIMEOUT
        )
    except requests.RequestException:
        _store(cache_key, None, ERROR_CACHE_EXPIRY)
        raise

    succeeded = response.status_code == 200 and not (
        is_failure and is_failure(response)
    )
    _store(
        cache_key,
        response,
        API_CACHE_EXPIRY if succeeded else ERROR_CACHE_EXPIRY,
    )
    return response
