"""Tests for :func:`~src.helpers.markdown_page.render_markdown`."""

from __future__ import annotations

import pytest

from src.helpers.markdown_page import render_markdown


def test_headings_lists_and_paragraphs() -> None:
    """Each kind of line the documents use gets its element."""
    html = render_markdown("# A\n\n### B\n\n* one\n* two\n\nText")

    assert html.split() == (
        "<h1>A</h1> <h3>B</h3> <ul> <li>one</li> <li>two</li> </ul> "
        "<p>Text</p>"
    ).split()


@pytest.mark.parametrize(
    "text", ["<script>alert(1)</script>", "a <img src=x onerror=alert(1)>"]
)
def test_raw_html_is_escaped(text: str) -> None:
    """Markup in a document is shown, not interpreted."""
    html = render_markdown(text)

    assert "<script" not in html
    assert "<img" not in html
    assert "&lt;" in html


def test_script_links_are_not_created() -> None:
    """A link cannot run a script."""
    assert "href" not in render_markdown("[x](javascript:alert(1))")
