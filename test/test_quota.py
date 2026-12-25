"""Tests for :mod:`src.api.quota` and for how routes use up API quotas."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Callable, Generator
from unittest.mock import MagicMock, patch

import pytest
from flask.testing import FlaskClient
from flask_login import login_user
from psn_fakes import ACCOUNT_ID, FakePSN, connected_psn

from src.api import quota
from src.api.quota import QuotaExceededError, spend_quota
from src.helpers import rate_limit
from src.models.user import User
from src.models.user_title import UserTitle


@pytest.fixture(autouse=True)
def _frozen_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep each test within a single rate limit window."""
    monkeypatch.setattr(rate_limit, "time", SimpleNamespace(time=lambda: 0))


def _spend_all(limit: int) -> int:
    """Send requests until refused, and return how many were allowed."""
    for sent in range(limit + 1):
        try:
            spend_quota("test", limit)
        except QuotaExceededError:
            return sent
    raise AssertionError("The budget was never used up.")


class TestSpendQuota:
    """Tests for :func:`spend_quota`."""

    def test_anonymous_visitors_share_a_third(
        self, route_app, db_session
    ) -> None:
        """Visitors who are not logged in cannot use the whole budget."""
        with route_app.test_request_context("/"):
            assert _spend_all(30) == 10

    def test_users_are_not_affected_by_others(
        self, route_app, db_session, make_user
    ) -> None:
        """A user can still act after others have used up their share."""
        users = [make_user(), make_user()]
        db_session.commit()

        with route_app.test_request_context("/"):
            assert _spend_all(30) == 10
        for user in users:
            with route_app.test_request_context("/"):
                login_user(user)
                assert _spend_all(30) == 10

    def test_share_and_window_can_be_chosen(
        self, route_app, db_session, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Counting starts again when the window is over."""
        with route_app.test_request_context("/"):
            for now in (0, 60):
                monkeypatch.setattr(
                    rate_limit, "time", SimpleNamespace(time=lambda: now)
                )
                spend_quota("test", 30, window=60, share=1)
                with pytest.raises(QuotaExceededError):
                    spend_quota("test", 30, window=60, share=1)

    def test_total_is_limited(self, route_app, db_session, make_user) -> None:
        """All users together cannot exceed the limit of the API."""
        users = [make_user() for _ in range(4)]
        db_session.commit()
        sent = 0
        for user in users:
            with route_app.test_request_context("/"):
                login_user(user)
                sent += _spend_all(30)

        assert sent == 30


@pytest.fixture()
def xbox_api(
    mock_openxbl_api_key: None,
) -> Generator[MagicMock, None, None]:
    """Stand in for OpenXBL, with a limit of 30 requests per hour."""
    response = MagicMock(status_code=200)
    response.json.return_value = {"content": {"achievements": []}}
    with (
        patch("src.api.xbox.OPENXBL_HOURLY_LIMIT", 30),
        patch("requests.request", return_value=response) as request,
    ):
        yield request


class TestGamePageRequests:
    """Regression tests: game pages could be used to drain the API quota."""

    def test_unknown_titles_cause_no_requests(
        self,
        client: FlaskClient,
        db_session,
        make_user,
        xbox_api: MagicMock,
    ) -> None:
        """Made-up title IDs are answered without asking OpenXBL."""
        make_user(username="gamer", email="g@example.com", xuid="1")
        db_session.commit()

        for title_id in range(20):
            response = client.get(f"/games/gamer/xbox/{title_id}")
            assert response.status_code == 302
            assert response.headers["Location"].endswith("/games/gamer")

        xbox_api.assert_not_called()

    def test_title_of_another_player_causes_no_requests(
        self,
        client: FlaskClient,
        db_session,
        make_user,
        make_title,
        xbox_api: MagicMock,
    ) -> None:
        """A game must be in this player's library, not just exist."""
        make_user(username="gamer", email="g@example.com", xuid="1")
        make_title(platform=1, platform_title_id="100")
        db_session.commit()

        assert client.get("/games/gamer/xbox/100").status_code == 302
        xbox_api.assert_not_called()

    def test_walking_a_library_leaves_quota_for_the_owner(
        self,
        client: FlaskClient,
        db_session,
        auth_user,
        make_title,
        switch_user: Callable[[FlaskClient, User], None],
        xbox_api: MagicMock,
    ) -> None:
        """Anonymous visitors run out before the owner of the library does."""
        auth_user.xuid = "1"
        for i in range(25):
            title = make_title(platform=1, platform_title_id=str(i))
            db_session.add(UserTitle(user_id=auth_user.id, title_id=title.id))
        db_session.commit()

        for i in range(24):
            response = client.get(f"/games/testuser/xbox/{i}")
            assert response.status_code == 200
        assert xbox_api.call_count == 10
        assert "Too many requests" in response.text

        switch_user(client, auth_user)
        response = client.get("/games/testuser/xbox/24")
        assert response.status_code == 200
        assert "Too many requests" not in response.text
        assert xbox_api.call_count == 11

    def test_walking_a_psn_library_leaves_quota_for_the_owner(
        self,
        client: FlaskClient,
        db_session,
        auth_user,
        make_title,
        switch_user: Callable[[FlaskClient, User], None],
    ) -> None:
        """Regression test: PSN requests were only limited per process."""
        trophy = {"trophyId": 0, "trophyName": "T", "trophyHidden": False}
        psn = FakePSN(lambda path, query: (200, {"trophies": [trophy]}))
        auth_user.psn_id = ACCOUNT_ID
        for i in range(80):
            title = make_title(
                platform=0,
                platform_title_id=f"NPWR{i:05}_00",
                media_type="trophy",
            )
            db_session.add(UserTitle(user_id=auth_user.id, title_id=title.id))
        db_session.commit()

        with connected_psn(psn):
            for i in range(79):
                response = client.get(f"/games/testuser/psn/NPWR{i:05}_00")
                assert response.status_code == 200
            assert "Too many requests" in response.text
            sent = len(psn.calls)

            switch_user(client, auth_user)
            response = client.get("/games/testuser/psn/NPWR00079_00")

        assert response.status_code == 200
        assert "Showing cached data" not in response.text
        assert len(psn.calls) > sent


def test_default_limits_match_the_plans(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without configuration the limits of the free plans apply."""
    assert quota.STEAM_HOURLY_LIMIT * 24 <= 100_000
    assert quota.OPENXBL_HOURLY_LIMIT > 0
