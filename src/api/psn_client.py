"""Guarded access to the PlayStation Network through PSNAWP.

PSNAWP wraps an unofficial API, and every request is made by one dedicated
PSN account.  To protect that account, and the web workers, this module:

* caps the number of requests each process may send,
* lets each visitor use only a part of them,
* fails fast instead of sleeping when that cap is reached,
* applies a timeout to every request,
* caches results, including per-user failures such as private profiles, and
* pauses all requests after a rate-limit or authentication error.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Callable
from typing import Any, TypeVar

import requests
from psnawp_api import PSNAWP
from psnawp_api.core.psnawp_exceptions import (
    PSNAWPAuthenticationError,
    PSNAWPBadRequestError,
    PSNAWPError,
    PSNAWPForbiddenError,
    PSNAWPInvalidTokenError,
    PSNAWPNotFoundError,
    PSNAWPTooManyRequestsError,
    PSNAWPUnauthorizedError,
)
from pyrate_limiter import Duration, Rate
from requests.adapters import HTTPAdapter

from .achievement_api import AchievementAPIError
from .quota import QuotaExceededError, spend_quota

logger = logging.getLogger(__name__)

T = TypeVar("T")
CacheKey = tuple[str | int | None, ...]

PSN_NPSSO: str | None = os.environ.get("PSN_NPSSO")

# PSN is believed to allow about 300 requests per 15 minutes.  This cap applies
# to each process.
MAX_REQUESTS_PER_WINDOW = 100
WINDOW_MINUTES = 15
# These two are counted across all processes, so the first one holds for any
# number of gunicorn workers.  All requests of a visitor can end up at the same
# process, so the share is a third of what one may send.
MAX_SHARED_REQUESTS_PER_WINDOW = 200
MAX_VISITOR_REQUESTS_PER_WINDOW = MAX_REQUESTS_PER_WINDOW // 3

REQUEST_TIMEOUT = 15
LOCK_TIMEOUT = 20
CACHE_EXPIRY = 60 * 60
ERROR_CACHE_EXPIRY = 5 * 60
PAUSE_SECONDS = 15 * 60


class PSNError(AchievementAPIError):
    """Raised when PSN data cannot be fetched."""


class PSNBudgetError(PSNError):
    """Raised when the visitor or this process may not send more requests.

    This is never cached, because it says nothing about the requested data.
    """


class _TimeoutAdapter(HTTPAdapter):
    """HTTP adapter that applies a default timeout to every request."""

    def send(self, request, *args: Any, **kwargs: Any) -> requests.Response:
        """Send *request*, adding a timeout when none was given."""
        if kwargs.get("timeout") is None:
            kwargs["timeout"] = REQUEST_TIMEOUT
        return super().send(request, *args, **kwargs)


class _FailFastLimiter:
    """Wrap a limiter so it raises instead of sleeping when exhausted.

    PSNAWP asks for a permit before every request, including logins.
    """

    def __init__(self, limiter: Any) -> None:
        self._limiter = limiter

    def try_acquire(self, name: str) -> bool:
        """Take one permit, or raise :class:`PSNBudgetError`."""
        # The visitor's share comes first, so that refused requests do not use
        # up the permits of this process, which everyone needs.
        try:
            spend_quota(
                "psn",
                MAX_SHARED_REQUESTS_PER_WINDOW,
                window=WINDOW_MINUTES * 60,
                share=MAX_VISITOR_REQUESTS_PER_WINDOW,
            )
        except QuotaExceededError as exc:
            raise PSNBudgetError(str(exc)) from exc
        if not self._limiter.try_acquire(name, blocking=False):
            raise PSNBudgetError(
                "Too many PSN requests right now. Please try again later."
            )
        return True


def _create_psnawp(npsso: str) -> PSNAWP:
    """Build a PSNAWP instance with fail-fast limits and timeouts."""
    psnawp = PSNAWP(
        npsso,
        rate_limit=Rate(
            MAX_REQUESTS_PER_WINDOW, Duration.MINUTE * WINDOW_MINUTES
        ),
    )
    builder: Any = psnawp.authenticator.request_builder
    builder.limiter = _FailFastLimiter(builder.limiter)
    builder.session.mount("https://", _TimeoutAdapter())
    return psnawp


class PSNClient:
    """Serialise, cache, and guard calls made through PSNAWP."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._psnawp: PSNAWP | None = None
        self._cache: dict[CacheKey, tuple[float, Any]] = {}
        self._paused_until: float = 0.0

    def call(
        self,
        key: CacheKey,
        func: Callable[[PSNAWP], T],
        *,
        fresh: bool = False,
    ) -> T:
        """Return the result of ``func(psnawp)``, cached under *key*.

        *func* must consume any PSNAWP iterator before returning, so that
        all requests happen while the lock is held.  With *fresh*, the request
        is sent even if the result is cached.

        Raises :class:`PSNError` with a message that is safe to display.
        """
        if not PSN_NPSSO:
            raise PSNError(
                "PSN_NPSSO is not set. Please add it to your .env file."
            )

        if not self._lock.acquire(timeout=LOCK_TIMEOUT):
            raise PSNError("PSN is busy. Please try again shortly.")
        try:
            cached = None if fresh else self._cache.get(key)
            if cached is not None and cached[0] > time.time():
                if isinstance(cached[1], PSNError):
                    raise PSNError(str(cached[1]))
                return cached[1]

            if self._paused_until > time.time():
                raise PSNError(
                    "PSN requests are paused after an error. "
                    "Please try again later."
                )

            result = self._fetch(key, func)
            self._store(key, result, CACHE_EXPIRY)
            return result
        finally:
            self._lock.release()

    def _fetch(self, key: CacheKey, func: Callable[[PSNAWP], T]) -> T:
        """Run *func* and translate failures into :class:`PSNError`."""
        try:
            if self._psnawp is None:
                self._psnawp = _create_psnawp(PSN_NPSSO or "")
            return func(self._psnawp)
        except PSNBudgetError:
            raise
        except PSNAWPTooManyRequestsError as exc:
            self._pause(exc)
            raise PSNError("PSN rate limit reached.") from exc
        except (
            PSNAWPAuthenticationError,
            PSNAWPInvalidTokenError,
            PSNAWPUnauthorizedError,
        ) as exc:
            self._reset_login()
            self._pause(exc)
            raise PSNError(
                "PSN login failed. The PSN_NPSSO token may have expired."
            ) from exc
        except PSNAWPForbiddenError as exc:
            error = PSNError(
                "This is private on PSN. Allow anyone to see your profile and "
                "trophies in your PlayStation privacy settings."
            )
            self._store(key, error, ERROR_CACHE_EXPIRY)
            raise error from exc
        except PSNAWPNotFoundError as exc:
            error = PSNError("Not found on PSN.")
            self._store(key, error, ERROR_CACHE_EXPIRY)
            raise error from exc
        except PSNAWPBadRequestError as exc:
            # An expired refresh token is also reported as a bad request, so
            # start again from the NPSSO token next time.
            self._reset_login()
            return self._fail(key, exc)
        except (PSNAWPError, requests.exceptions.RequestException) as exc:
            return self._fail(key, exc)
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            # The API is undocumented and its responses may change shape.
            return self._fail(key, exc)

    def _fail(self, key: CacheKey, exc: Exception) -> Any:
        """Log *exc*, remember the failure briefly, and raise."""
        logger.warning("PSN request failed: %s", type(exc).__name__)
        error = PSNError("Failed to fetch data from PSN.")
        self._store(key, error, ERROR_CACHE_EXPIRY)
        raise error from exc

    def _pause(self, exc: Exception) -> None:
        """Stop sending requests for a while."""
        logger.error(
            "Pausing PSN requests for %d seconds after %s",
            PAUSE_SECONDS,
            type(exc).__name__,
        )
        self._paused_until = time.time() + PAUSE_SECONDS

    def _reset_login(self) -> None:
        """Forget the current tokens but keep the request allowance."""
        if self._psnawp is not None:
            self._psnawp.authenticator.token_response = None

    def _store(self, key: CacheKey, value: Any, lifetime: int) -> None:
        """Cache *value* and drop entries that have expired."""
        now = time.time()
        self._cache = {k: v for k, v in self._cache.items() if v[0] > now}
        self._cache[key] = (now + lifetime, value)


psn_client = PSNClient()
