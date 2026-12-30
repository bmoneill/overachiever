"""
Title and description of the pages that guides link to.

The pages belong to other websites, which can be slow on purpose.  Only a few
requests at a time may therefore wait for one, and only for a few seconds.
Guides are saved without a title and description otherwise.
"""

from __future__ import annotations

import logging
import threading
from html import unescape

from bs4 import BeautifulSoup

from .safe_fetch import TOTAL_TIMEOUT, fetch_public_text

logger = logging.getLogger(__name__)

# Per worker process.  Keep this below GUNICORN_THREADS (4 by default), so that
# there are always threads left for other requests.
MAX_FETCHES: int = 2
# A bit more than the fetch itself may take, for reading the page.
MAX_WAIT: float = TOTAL_TIMEOUT + 1

Metadata = tuple[str | None, str | None]

_slots = threading.BoundedSemaphore(MAX_FETCHES)


def _parse(html: str) -> Metadata:
    """
    Return the title and description from the meta tags of a page.

    Open Graph tags are preferred, with fallbacks to standard HTML tags.  HTML
    entities are decoded and whitespace is normalized.

    :param html: The source of the page.
    """
    title = None
    description = None
    soup = BeautifulSoup(html, "html.parser")

    # Title: prefer Open Graph, fall back to <title>
    og_title = soup.find("meta", property="og:title")
    if og_title and og_title.get("content"):
        title = og_title["content"]
    elif soup.title and soup.title.string:
        title = soup.title.string

    # Description: prefer Open Graph, fall back to <meta name="description">
    og_desc = soup.find("meta", property="og:description")
    if og_desc and og_desc.get("content"):
        description = og_desc["content"]
    else:
        meta_desc = soup.find("meta", attrs={"name": "description"})
        if meta_desc and meta_desc.get("content"):
            description = meta_desc["content"]

    return _clean(title), _clean(description)


def _clean(text: str | None) -> str | None:
    """Decode HTML entities, and replace all whitespace with single spaces."""
    return " ".join(unescape(text).split()) or None if text else None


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
            result.append(_parse(fetch_public_text(url)))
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
