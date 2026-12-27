"""
Cache of API responses shared by all worker processes.

A cache in memory would exist once per worker, and each of them would send the
same request again.
"""

from __future__ import annotations

import hashlib
import logging
import time
import zlib
from dataclasses import dataclass

import requests
from sqlalchemy import delete, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.exc import OperationalError

from ..models import db
from ..models.cached_response import CachedResponse

logger = logging.getLogger(__name__)

MAX_CACHE_ENTRIES: int = 2000


@dataclass(frozen=True)
class CacheEntry:
    """A cached result.

    ``response`` is ``None`` if the request failed without any response.
    """

    response: requests.Response | None


def build_cache_key(url: str, params: dict | None = None) -> str:
    """
    Build a cache key for the given URL and parameters.

    It is a hash, because the parameters can contain an API key, which must not
    end up in the database.
    """
    return hashlib.sha256(f"{url}{params}".encode()).hexdigest()


def load(key: str) -> CacheEntry | None:
    """Return the cache entry for ``key`` unless it is missing or expired."""
    query = select(CachedResponse.status_code, CachedResponse.body).where(
        CachedResponse.key == key, CachedResponse.expires_at > time.time()
    )
    with db.engine.connect() as connection:
        row = connection.execute(query).one_or_none()
    if row is None:
        return None
    if row.status_code is None:
        return CacheEntry(None)

    response = requests.Response()
    response.status_code = row.status_code
    # There is no public way to create a response with a body.
    response._content = zlib.decompress(row.body)
    return CacheEntry(response)


def store(key: str, response: requests.Response | None, expiry: int) -> None:
    """
    Cache ``response``, dropping expired entries, and the oldest if too many.

    Only the status and the body are kept.  The entry is written in a
    transaction of its own.  Like :func:`src.helpers.rate_limit.allow`, this
    must not be called while the current session has uncommitted changes.

    :param key: Result of :func:`build_cache_key`.
    :param response: ``None`` for a request that failed without any response.
    :param expiry: How long the entry may be used, in seconds.
    """
    now = time.time()
    values = {
        "stored_at": now,
        "expires_at": now + expiry,
        "status_code": None if response is None else response.status_code,
        "body": None if response is None else zlib.compress(response.content),
    }
    surplus = (
        select(CachedResponse.key)
        .order_by(CachedResponse.stored_at.desc())
        .offset(MAX_CACHE_ENTRIES)
    )
    try:
        with db.engine.begin() as connection:
            connection.execute(
                insert(CachedResponse)
                .values(key=key, **values)
                .on_conflict_do_update(index_elements=["key"], set_=values)
            )
            connection.execute(
                delete(CachedResponse).where(CachedResponse.expires_at <= now)
            )
            connection.execute(
                delete(CachedResponse).where(CachedResponse.key.in_(surplus))
            )
    except OperationalError:
        # Others may keep the database locked for too long.  The response is
        # still good, so this is no reason to fail.
        logger.warning("Could not cache an API response.", exc_info=True)
