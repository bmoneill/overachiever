"""Tests for :mod:`src.routes.guides`.

Covers the per-game guides page (``/guides/<platform>/<title_id>``),
including invalid-platform handling.
"""

from __future__ import annotations

from typing import Callable

from flask.testing import FlaskClient


def test_guides_index_is_gone(client: FlaskClient) -> None:
    """The list of all guides was removed."""
    assert client.get("/guides").status_code == 404


class TestPublicGameGuides:
    """Tests for the ``GET /guides/<platform>/<title_id>`` endpoint."""

    def test_game_guides_returns_200(
        self,
        client: FlaskClient,
        db_session,
        make_title,
        make_user,
        make_achievement,
        make_guide,
    ) -> None:
        """A valid platform and title_id should render the game guides page."""
        title = make_title(platform=1, platform_title_id="300")
        achievement = make_achievement(title=title)
        user = make_user()
        make_guide(
            user=user,
            achievement=achievement,
            platform_id=title.platform,
            title_id=title.platform_title_id,
        )
        db_session.commit()

        response = client.get(f"/guides/xbox/{title.platform_title_id}")

        assert response.status_code == 200

    def test_game_guides_invalid_platform_aborts(
        self, client: FlaskClient
    ) -> None:
        """An unrecognised platform slug should abort with a redirect."""
        response = client.get("/guides/invalid/123")

        assert response.status_code == 302


class TestQueryCount:
    """Regression tests: the pages ran a query for each guide."""

    def test_guides(
        self,
        client: FlaskClient,
        db_session,
        make_title,
        make_achievement,
        make_guide,
        make_user,
        record_queries: Callable,
    ) -> None:
        """The number of queries does not depend on the number of guides."""
        for i in range(20):
            title = make_title(platform=1, platform_title_id=str(i))
            make_guide(
                achievement=make_achievement(title=title), title_id=str(i)
            )
        for _ in range(20):
            achievement = make_achievement(title=title)
            make_guide(achievement=achievement, title_id="19", user=make_user())
        db_session.commit()

        db_session.expire_all()
        with record_queries() as queries:
            assert client.get("/guides/xbox/19").status_code == 200
        assert len(queries) <= 6
