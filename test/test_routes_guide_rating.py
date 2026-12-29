"""Tests for the ``POST /api/guides/<id>/rate`` endpoint."""

from __future__ import annotations

from typing import Any, Callable

import pytest
from flask.testing import FlaskClient

from src.models.guide_rating import GuideRating
from src.models.user import User


@pytest.fixture()
def rate_path(make_guide, db_session) -> str:
    """The address for rating an existing guide."""
    guide = make_guide()
    db_session.commit()
    return f"/api/guides/{guide.id}/rate"


class TestRateGuide:
    """Tests for :func:`src.routes.guide_rating_routes.rate_guide`."""

    def test_vote_can_be_cast_changed_and_removed(
        self, auth_client: FlaskClient, rate_path: str
    ) -> None:
        """Repeating a vote removes it, and another one replaces it."""
        votes = [
            auth_client.post(rate_path, json={"rating": rating}).get_json()
            for rating in (True, False, False)
        ]

        assert votes == [
            {"up": 1, "down": 0, "user_vote": True},
            {"up": 0, "down": 1, "user_vote": False},
            {"up": 0, "down": 0, "user_vote": None},
        ]
        assert GuideRating.query.count() == 0

    def test_double_click(
        self,
        auth_client: FlaskClient,
        auth_user: User,
        rate_path: str,
        run_before_insert: Callable[[str, str], None],
    ) -> None:
        """Regression test: one of two identical requests got a 500."""
        run_before_insert(
            "guide_rating",
            "INSERT INTO guide_rating (guide_id, user_id, rating)"
            f" VALUES (1, {auth_user.id}, 1)",
        )

        response = auth_client.post(rate_path, json={"rating": True})

        assert response.status_code == 200

    def test_expired_login(self, client: FlaskClient, rate_path: str) -> None:
        """Regression test: the script got the login page instead."""
        response = client.post(rate_path, json={"rating": True})

        assert response.status_code == 401
        assert response.is_json
        assert GuideRating.query.count() == 0

    def test_guide_deleted_meanwhile(
        self,
        auth_client: FlaskClient,
        rate_path: str,
        run_before_query: Callable[[str, str], list[str]],
    ) -> None:
        """A vote left behind could later count for another guide."""
        done = run_before_query("FROM guide_rating", "DELETE FROM guides")

        response = auth_client.post(rate_path, json={"rating": True})

        assert done
        assert response.status_code == 404
        assert GuideRating.query.count() == 0

    @pytest.mark.parametrize(
        "body", [5, [1], "rating", None, {}, {"rating": 1}]
    )
    def test_malformed_body_is_rejected(
        self, auth_client: FlaskClient, rate_path: str, body: Any
    ) -> None:
        """Regression test: a number instead of an object caused a 500."""
        assert auth_client.post(rate_path, json=body).status_code == 400

    @pytest.mark.parametrize("guide_id", [999, 10**20])
    def test_unknown_guide(
        self, auth_client: FlaskClient, guide_id: int
    ) -> None:
        """Regression test: IDs too large for the database caused a 500."""
        response = auth_client.post(
            f"/api/guides/{guide_id}/rate", json={"rating": True}
        )
        assert response.status_code == 404
