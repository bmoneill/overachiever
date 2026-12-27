"""Turn the legal documents into HTML with markdown-it-py."""

from __future__ import annotations

from markdown_it import MarkdownIt

# Raw HTML in a document is escaped, so the result is safe to put in a page.
_PARSER = MarkdownIt("commonmark", {"html": False})


def render_markdown(text: str) -> str:
    """
    Return ``text`` as HTML.

    :param text: A CommonMark document.
    """
    return _PARSER.render(text)
