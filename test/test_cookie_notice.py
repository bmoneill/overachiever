"""Tests for the cookie notice."""

from __future__ import annotations

import pytest
from flask.testing import FlaskClient


def _shows_notice(client: FlaskClient) -> bool:
    """Return whether a page contains the notice."""
    page = client.get("/privacy").get_data(as_text=True)
    return 'class="cookie-notice"' in page


def test_new_visitor_sees_notice_and_gets_no_cookie(
    client: FlaskClient,
) -> None:
    """Looking at a page does not store anything."""
    assert _shows_notice(client)
    assert "Set-Cookie" not in client.get("/privacy").headers


def test_closed_notice_stays_closed(client: FlaskClient) -> None:
    """Closing returns to the same page, which then has no notice."""
    response = client.post("/cookie-notice", data={"next": "/privacy?a=b"})

    assert response.location == "/privacy?a=b"
    cookie = client.get_cookie("cookie_notice")
    assert cookie is not None and cookie.http_only
    assert not _shows_notice(client)


@pytest.mark.parametrize("target", ["https://example.com/", "//example.com"])
def test_closing_does_not_redirect_elsewhere(
    client: FlaskClient, target: str
) -> None:
    """The return address cannot lead to another website."""
    response = client.post("/cookie-notice", data={"next": target})
    assert response.location == "/"
