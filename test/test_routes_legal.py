"""Tests for the Terms of Service and Privacy Policy pages."""

from __future__ import annotations

import pytest
from flask.testing import FlaskClient


@pytest.mark.parametrize(
    "url, heading",
    [
        ("/terms", "OverAchiever Terms of Service"),
        ("/privacy", "Overachiever Privacy Policy"),
    ],
)
def test_page_shows_the_document(
    client: FlaskClient, db_session, url: str, heading: str
) -> None:
    """Visitors can read both documents without logging in."""
    response = client.get(url)

    assert response.status_code == 200
    assert f"<h1>{heading}</h1>" in response.text


def test_footer_links_to_both_documents(
    client: FlaskClient, db_session
) -> None:
    """Every page has the links in its footer."""
    html = client.get("/login").text
    footer = html[html.index('<footer class="site-footer">') :]

    assert 'href="/terms"' in footer
    assert 'href="/privacy"' in footer
