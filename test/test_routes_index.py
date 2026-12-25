"""Tests for :mod:`src.routes.index`.

Covers the index (``/``) route, verifying that unauthenticated visitors
receive a rendered landing page and authenticated users are redirected
to their timeline.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest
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


class TestIndexCommunityContent:
    """Tests for the community sections shown to logged-out visitors."""

    def test_shows_community_activity(
        self,
        client: FlaskClient,
        make_user,
        make_title,
        make_achievement,
        make_user_achievement,
        make_user_title,
    ) -> None:
        """Unlocks, totals, popular games and rankings are all rendered."""
        user = make_user(
            username="alice", email_verified=True, achievement_count=1234
        )
        title = make_title(name="Halo Infinite")
        achievement = make_achievement(
            title=title, achievement_name="First Strike", rarity=1.5
        )
        make_user_title(user=user, title=title)
        make_user_achievement(
            user=user,
            achievement=achievement,
            time_unlocked="2025-01-01T00:00:00Z",
        )

        html = client.get("/").get_data(as_text=True)

        for text in (
            "Just unlocked",
            "First Strike",
            "Jan 1, 2025",
            "1,234",
            "Popular games",
            "Halo Infinite",
            "Rarest unlocks",
            "1.5% of players",
            "Top achievers",
        ):
            assert text in html
        assert 'href="/profile/alice"' in html

    def test_tiny_rarity_is_not_shown_as_zero(
        self, client: FlaskClient, make_achievement, make_user_achievement
    ) -> None:
        """A rarity that rounds to 0.0% is worded instead."""
        make_user_achievement(achievement=make_achievement(rarity=0.02))

        html = client.get("/").get_data(as_text=True)

        assert "Under 0.1% of players" in html

    def test_empty_database_hides_sections(self, client: FlaskClient) -> None:
        """A new installation shows no empty community sections."""
        html = client.get("/").get_data(as_text=True)

        for text in ("Just unlocked", "Popular games", "Rarest unlocks"):
            assert text not in html

    def test_escapes_player_supplied_text(
        self, client: FlaskClient, make_user, make_user_achievement
    ) -> None:
        """Usernames are escaped in the feed."""
        make_user_achievement(
            user=make_user(username="<b>x</b>"),
            time_unlocked="2025-01-01T00:00:00Z",
        )

        assert "<b>x</b>" not in client.get("/").get_data(as_text=True)

    @pytest.mark.parametrize("allowed", [True, False])
    def test_sign_up_follows_registration_setting(
        self, client: FlaskClient, allowed: bool
    ) -> None:
        """The sign-up button only appears when registration is open."""
        with patch("src.routes.index.ALLOW_REGISTRATION", allowed):
            html = client.get("/").get_data(as_text=True)

        assert ('href="/register"' in html) is allowed
