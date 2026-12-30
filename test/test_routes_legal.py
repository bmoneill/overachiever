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


@pytest.mark.parametrize("url", ["/terms", "/privacy"])
def test_page_shows_the_configured_contact(
    client: FlaskClient, db_session, url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression test: every site named the author as its contact."""
    monkeypatch.setenv("OPERATOR_CONTACT", "Jo & Co, admin@site.example")
    html = client.get(url).text
    assert "contact: Jo &amp; Co, admin@site.example</p>" in html

    monkeypatch.delenv("OPERATOR_CONTACT")
    html = client.get(url).text
    assert "contact: the operator of this website</p>" in html
    assert "{contact}" not in html


def test_terms_name_a_jurisdiction(client: FlaskClient, db_session) -> None:
    """Regression test: the terms left open whose law applies."""
    html = client.get("/terms").text

    assert "laws of the Commonwealth of Massachusetts, United States" in html


def test_footer_links_to_both_documents(
    client: FlaskClient, db_session
) -> None:
    """Every page has the links in its footer."""
    html = client.get("/login").text
    footer = html[html.index('<footer class="site-footer">') :]

    assert 'href="/terms"' in footer
    assert 'href="/privacy"' in footer
