"""Tests for :mod:`src.routes.all_games`.

Covers the two public endpoints exposed by the all-games route module:

* ``GET /games`` – lists every title in the database.
* ``GET /games/title/<int:title_id>`` – shows achievements for a single title.
"""

from __future__ import annotations

from typing import Callable
from unittest.mock import patch

import pytest
from flask.testing import FlaskClient

# ===================================================================
# GET /games
# ===================================================================


class TestAllGames:
    """Tests for the ``GET /games`` endpoint."""

    def test_all_games_empty_returns_200(self, client: FlaskClient) -> None:
        """An empty database should still yield a 200 response."""
        response = client.get("/games")

        assert response.status_code == 200

    def test_all_games_with_titles_returns_200(
        self,
        client: FlaskClient,
        make_title,
        make_achievement,
        db_session,
    ) -> None:
        """When titles exist the page should return 200 and contain their names."""
        make_title(name="Halo Infinite", platform=1, platform_title_id="100")
        steam_title = make_title(
            name="Portal 2", platform=2, platform_title_id="200"
        )
        # The template hides Steam titles with zero achievements, so we
        # create one to ensure Portal 2 is rendered.
        make_achievement(title=steam_title)
        db_session.commit()

        response = client.get("/games")

        assert response.status_code == 200
        assert b"Halo Infinite" in response.data
        assert b"Portal 2" in response.data

    def test_steam_games_without_achievements(
        self, client: FlaskClient, make_title, make_guide, db_session
    ) -> None:
        """They are only listed if they have guides, which are linked there."""
        make_title(name="Empty", platform=2, platform_title_id="300")
        make_title(name="Guided", platform=2, platform_title_id="400")
        make_guide(platform_id=2, title_id="400", achievement_id=None)
        db_session.commit()

        page = client.get("/games").text

        assert "Empty" not in page
        assert "Guided" in page
        assert "1 guide<" in page

    def test_sorting_ignores_surrounding_whitespace(
        self, client: FlaskClient, make_title, db_session
    ) -> None:
        """A leading space must not put a game at the top of the list."""
        make_title(name=" Medal of Honor: Airborne ")
        make_title(name="Halo Infinite")
        db_session.commit()

        page = client.get("/games").get_data(as_text=True)

        halo = page.index('data-name="halo infinite"')
        medal = page.index('data-name="medal of honor: airborne"')
        assert halo < medal


# ===================================================================
# GET /games/title/<int:title_id>
# ===================================================================


class TestAllGameAchievements:
    """Tests for the ``GET /games/title/<int:title_id>`` endpoint."""

    @patch("src.routes.all_games.resolve_xbox_icon_fallbacks")
    def test_all_game_achievements_existing_returns_200(
        self,
        mock_resolve: object,
        client: FlaskClient,
        make_title,
        db_session,
    ) -> None:
        """A valid title id should return 200."""
        title = make_title(
            name="Halo Infinite",
            platform=1,
            platform_title_id="100",
        )
        db_session.commit()

        response = client.get(f"/games/title/{title.id}")

        assert response.status_code == 200

    def test_all_game_achievements_nonexistent_redirects(
        self,
        client: FlaskClient,
    ) -> None:
        """A nonexistent title id should redirect to ``/games``."""
        response = client.get("/games/title/999")

        assert response.status_code == 302
        assert response.headers["Location"].endswith("/games")

    @patch("src.routes.all_games.resolve_xbox_icon_fallbacks")
    def test_all_game_achievements_with_achievements(
        self,
        mock_resolve: object,
        client: FlaskClient,
        make_title,
        make_achievement,
        db_session,
    ) -> None:
        """Achievements associated with the title should appear in the response."""
        title = make_title(
            name="Halo Infinite",
            platform=1,
            platform_title_id="100",
        )
        make_achievement(
            title=title,
            achievement_name="First Strike",
        )
        make_achievement(
            title=title,
            achievement_name="Completionist",
        )
        db_session.commit()

        response = client.get(f"/games/title/{title.id}")

        assert response.status_code == 200
        assert b"First Strike" in response.data
        assert b"Completionist" in response.data


class TestNumericUsernames:
    """Titles and users share the ``/games/`` prefix."""

    def test_user_with_numeric_name(
        self, client: FlaskClient, db_session, make_user, make_title
    ) -> None:
        """Regression test: the title with that ID was shown instead."""
        title = make_title(name="Some Game")
        make_user(username=str(title.id), email="n@example.com")
        db_session.commit()

        response = client.get(f"/games/{title.id}")

        assert response.status_code == 200
        assert "Some Game" not in response.text

    def test_old_title_address_still_works(
        self, client: FlaskClient, db_session, make_title
    ) -> None:
        """Existing links lead to the new address."""
        title = make_title()
        db_session.commit()

        response = client.get(f"/games/{title.id}")

        assert response.headers["Location"] == f"/games/title/{title.id}"

    @pytest.mark.parametrize("title_id", ["9" * 19, "9" * 30, "9" * 5000])
    def test_huge_numbers(self, client: FlaskClient, title_id: str) -> None:
        """Regression test: numbers too large for the database gave a 500."""
        response = client.get(f"/games/{title_id}", follow_redirects=True)

        assert response.status_code in (200, 404)


class TestQueryCount:
    """Regression tests: the pages ran several queries for each row."""

    def test_game_list(
        self,
        client: FlaskClient,
        db_session,
        make_title,
        make_achievement,
        make_guide,
        record_queries: Callable,
    ) -> None:
        """The number of queries does not depend on the number of titles."""
        titles = [make_title(platform_title_id=str(i)) for i in range(20)]
        achievements = [make_achievement(title=titles[3]) for _ in range(4)]
        for _ in range(2):
            make_guide(achievement=achievements[0], title_id="3")
        db_session.commit()

        with record_queries() as queries:
            page = client.get("/games").text

        assert len(queries) <= 5
        assert "4 achievements" in page
        assert "2 guides" in page

    def test_title(
        self,
        client: FlaskClient,
        db_session,
        make_title,
        make_achievement,
        make_guide,
        record_queries: Callable,
    ) -> None:
        """The number of queries does not depend on the achievements."""
        title = make_title()
        achievements = [make_achievement(title=title) for _ in range(20)]
        for _ in range(3):
            make_guide(achievement=achievements[0])
        db_session.commit()
        path = f"/games/title/{title.id}"

        with record_queries() as queries:
            page = client.get(path).text

        assert len(queries) <= 6
        assert "3 guides" in page
