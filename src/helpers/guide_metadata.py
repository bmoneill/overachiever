"""
Title and description of the pages that guides link to.

The pages belong to other websites, which can be slow on purpose.  Only a few
requests at a time may therefore wait for one, and only for a few seconds.
Guides are saved without a title and description otherwise.
"""

from __future__ import annotations

import logging
import threading

from .html_metadata import Metadata, parse_metadata
from .safe_fetch import TOTAL_TIMEOUT, fetch_public_text

logger = logging.getLogger(__name__)

# Per worker process.  Keep this below GUNICORN_THREADS (4 by default), so that
# there are always threads left for other requests.
MAX_FETCHES: int = 2
# A bit more than the fetch itself may take, for reading the page.
MAX_WAIT: float = TOTAL_TIMEOUT + 1

_slots = threading.BoundedSemaphore(MAX_FETCHES)


def fetch_url_metadata(url: str) -> Metadata:
    """
    Fetch the title and description from a URL's HTML meta tags.

    The URL comes from users, so it is only fetched if it is on the public
    internet (see :mod:`src.helpers.safe_fetch`).

    :param url: The URL to fetch metadata from.
    :return: A tuple of (title, description), where each may be None if not
        found.
    """
    if not _slots.acquire(blocking=False):
        logger.warning("Too many guides are being fetched, skipped %r", url)
        return None, None

    result: list[Metadata] = []

    def run() -> None:
        """Fetch and read the page."""
        try:
            result.append(parse_metadata(fetch_public_text(url)))
        except Exception:
            logger.exception("Error fetching URL metadata for %r", url)
        finally:
            _slots.release()

    # The deadline of the fetch does not cover looking up the host name, which
    # another website can delay as well.  A thread can be left to finish on its
    # own.  It keeps its slot until then, so that they cannot pile up.
    thread = threading.Thread(target=run, daemon=True)
    try:
        thread.start()
    except RuntimeError:  # The system has no threads left.
        _slots.release()
        logger.exception("Could not fetch URL metadata for %r", url)
        return None, None
    thread.join(MAX_WAIT)
    return result[0] if result else (None, None)
