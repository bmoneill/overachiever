"""Tests for :func:`~src.helpers.markdown_page.render_markdown`."""

from __future__ import annotations

from src.helpers.markdown_page import render_markdown


def test_headings_lists_and_paragraphs() -> None:
    """Each supported kind of line gets its element."""
    html = render_markdown("# A\n\n### B\n\n* one\n* two\n\nText")

    assert html.split("\n") == [
        "<h1>A</h1>",
        "<h3>B</h3>",
        "<ul>",
        "<li>one</li>",
        "<li>two</li>",
        "</ul>",
        "<p>Text</p>",
    ]


def test_list_at_the_end_is_closed() -> None:
    """A document may end with a list."""
    assert render_markdown("* one").endswith("</ul>")


def test_text_is_escaped() -> None:
    """Markup in a document is shown, not interpreted."""
    assert render_markdown("<script>") == "<p>&lt;script&gt;</p>"
