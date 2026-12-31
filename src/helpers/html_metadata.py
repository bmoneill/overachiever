"""
Read the title and description of a web page.

The pages are chosen by users, so they can be written to be expensive to read.
They are therefore scanned once, without building a tree of them, and only for
a limited time.
"""

from __future__ import annotations

import time
from html import unescape
from html.parser import HTMLParser

PARSE_TIMEOUT: float = 1.0
_CHUNK_SIZE: int = 16 * 1024
# The most that a single unfinished tag or comment may take up.  Reading one
# with very many attributes would use a lot of memory, whatever the time limit.
_MAX_UNFINISHED: int = 64 * 1024

Metadata = tuple[str | None, str | None]


class _MetadataParser(HTMLParser):
    """Collects the meta tags and title that describe a page."""

    def __init__(self) -> None:
        super().__init__()
        # The first content of each kind of meta tag, by its name.
        self.meta: dict[str, str] = {}
        self.title_parts: list[str] = []
        self._in_title = False
        self._title_done = False

    @property
    def has_open_graph(self) -> bool:
        """Whether nothing further down the page could change the result."""
        return "og:title" in self.meta and "og:description" in self.meta

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        """Note the start of the title, and keep the meta tags of interest."""
        if tag == "title":
            self._in_title = not self._title_done
        elif tag == "meta":
            values = dict(attrs)
            content = values.get("content")
            if not content:
                return
            if values.get("property") in ("og:title", "og:description"):
                self.meta.setdefault(str(values["property"]), content)
            elif values.get("name") == "description":
                self.meta.setdefault("description", content)

    def handle_endtag(self, tag: str) -> None:
        """Note the end of the title.  Only the first one counts."""
        if tag == "title" and self._in_title:
            self._in_title = False
            self._title_done = True

    def handle_data(self, data: str) -> None:
        """Collect the text of the title."""
        if self._in_title:
            self.title_parts.append(data)


def _clean(text: str | None) -> str | None:
    """Decode HTML entities, and replace all whitespace with single spaces."""
    return " ".join(unescape(text).split()) or None if text else None


def parse_metadata(html: str, timeout: float = PARSE_TIMEOUT) -> Metadata:
    """
    Return the title and description from the meta tags of a page.

    Open Graph tags are preferred, with fallbacks to standard HTML tags.  HTML
    entities are decoded and whitespace is normalized.  Whatever was found by
    the time the time limit is reached is returned.

    :param html: The source of the page.
    :param timeout: The number of seconds after which to stop reading.
    """
    parser = _MetadataParser()
    deadline = time.monotonic() + timeout
    for start in range(0, len(html), _CHUNK_SIZE):
        parser.feed(html[start : start + _CHUNK_SIZE])
        if parser.has_open_graph or time.monotonic() > deadline:
            break
        # The contents of scripts and the like are waited for as a whole.
        if parser.cdata_elem is None and len(parser.rawdata) > _MAX_UNFINISHED:
            break
    else:
        parser.close()

    title = parser.meta.get("og:title") or "".join(parser.title_parts)
    description = parser.meta.get("og:description") or parser.meta.get(
        "description"
    )
    return _clean(title), _clean(description)
