"""Tests for :mod:`src.routes.index`.

Covers the index (``/``) route, verifying that unauthenticated visitors
receive a rendered landing page and authenticated users are redirected
to their timeline.
"""

from __future__ import annotations

from flask.testing import FlaskClient


class TestIndexRoute:
    """Tests for the ``GET /`` endpoint."""

    def test_index_unauthenticated_returns_200(
        self, client: FlaskClient
    ) -> None:
        """An unauthenticated GET / should return a 200 status code."""
        response = client.get("/")

        assert response.status_code == 200

    def test_index_authenticated_redirects_to_timeline(
        self, auth_client: FlaskClient
    ) -> None:
        """An authenticated GET / should redirect (302) to /timeline."""
        response = auth_client.get("/")

        assert response.status_code == 302
        assert "/timeline" in response.headers["Location"]


class TestIndexRecentGuides:
    """Tests for the "Recently Submitted Guides" section of ``GET /``."""

    def test_shows_title_description_then_game(
        self, client: FlaskClient, make_guide
    ) -> None:
        """Title, description and linked game appear in that order."""
        make_guide(
            title="My Guide Title",
            description="My guide description",
            url="https://example.com/unique-guide-url",
        )

        html = client.get("/").get_data(as_text=True)

        title_pos = html.index("My Guide Title")
        desc_pos = html.index("My guide description")
        game_pos = html.index('class="guide-context"')
        assert title_pos < desc_pos < game_pos

    def test_url_not_displayed_as_text(
        self, client: FlaskClient, make_guide
    ) -> None:
        """The guide URL is only used as a link target, not shown as text."""
        make_guide(
            title="Linked Title",
            url="https://example.com/unique-guide-url",
        )

        html = client.get("/").get_data(as_text=True)

        assert 'href="https://example.com/unique-guide-url"' in html
        assert ">https://example.com/unique-guide-url<" not in html
        assert 'class="guide-url"' not in html
