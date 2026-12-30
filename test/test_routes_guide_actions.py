"""Tests for deleting and reporting guides through the pages."""

from __future__ import annotations

from typing import Callable
from unittest.mock import patch

import pytest
from flask.testing import FlaskClient

from src.helpers import guide_reports
from src.models.guide import Guide
from src.models.guide_rating import GuideRating
from src.models.guide_report import GuideReport

PAGE = "/guides/xbox/500"


@pytest.fixture()
def guide_id(db_session, auth_user, make_title, make_guide) -> int:
    """The ID of a guide by the logged-in user."""
    make_title(platform=1, platform_title_id="500")
    guide = make_guide(user=auth_user, title_id="500", achievement_id=None)
    db_session.commit()
    return guide.id


@pytest.fixture()
def other_guide_id(db_session, guide_id, make_guide) -> int:
    """The ID of a guide by somebody else on the same page."""
    guide = make_guide(title_id="500", achievement_id=None)
    db_session.commit()
    return guide.id


def _press(client: FlaskClient, action: str, guide_id: int) -> str:
    """Send the form of a guide's button, and return the page after that."""
    html = client.get(PAGE).text
    token = html.split('name="csrf_token" value="')[1].split('"')[0]
    response = client.post(
        f"/guide/{guide_id}/{action}",
        data={"csrf_token": token, "redirect_url": PAGE},
    )
    assert response.headers["Location"] == PAGE
    return client.get(PAGE).text


def test_buttons(
    auth_client: FlaskClient, guide_id: int, other_guide_id: int
) -> None:
    """Users can delete their own guides, and report those of others."""
    page = auth_client.get(PAGE).text

    assert f'action="/guide/{guide_id}/delete"' in page
    assert f'action="/guide/{other_guide_id}/report"' in page
    assert f'action="/guide/{guide_id}/report"' not in page
    assert f'action="/guide/{other_guide_id}/delete"' not in page


def test_visitors_have_no_buttons(client: FlaskClient, guide_id: int) -> None:
    """Both need a login."""
    assert 'action="/guide/' not in client.get(PAGE).text


@pytest.mark.parametrize("action", ["delete", "report"])
class TestBoth:
    """What both buttons have in common."""

    def test_need_a_login(
        self, client: FlaskClient, guide_id: int, action: str
    ) -> None:
        """Visitors have to log in, which leads to the guide."""
        response = client.post(f"/guide/{guide_id}/{action}")

        assert "/login" in response.headers["Location"]
        assert Guide.query.count() == 1
        assert GuideReport.query.count() == 0

    def test_need_a_token(
        self, auth_client: FlaskClient, guide_id, other_guide_id, action: str
    ) -> None:
        """Requests without one change nothing."""
        for some_id in (guide_id, other_guide_id):
            auth_client.post(f"/guide/{some_id}/{action}")

        assert "This form has expired" in auth_client.get(PAGE).text
        assert Guide.query.count() == 2
        assert GuideReport.query.count() == 0

    def test_after_login(
        self,
        auth_client: FlaskClient,
        db_session,
        guide_id: int,
        make_title,
        make_achievement,
        make_guide,
        action: str,
    ) -> None:
        """The login page leads to the address of the form."""
        title = make_title(platform=2, platform_title_id="7")
        achievement = make_achievement(title=title, achievement_id="3")
        other = make_guide(achievement=achievement, platform_id=2, title_id="7")
        db_session.commit()

        pages = [
            auth_client.get(f"/guide/{i}/{action}").headers["Location"]
            for i in (guide_id, other.id, 999)
        ]

        assert pages == [PAGE, "/guides/steam/7/achievement/3", "/"]
        assert Guide.query.count() == 2

    def test_deleted_guide(
        self, auth_client: FlaskClient, guide_id: int, action: str
    ) -> None:
        """Somebody else can have removed it since the page was loaded."""
        page = _press(auth_client, action, 999)

        assert "This guide has already been deleted." in page


class TestDelete:
    """Tests for :func:`src.routes.delete_guide.delete_guide`."""

    def test_own_guide(
        self,
        auth_client: FlaskClient,
        db_session,
        guide_id: int,
        other_guide_id: int,
        make_user,
        make_guide_rating,
    ) -> None:
        """Its ratings and reports go too, but not those of other guides."""
        for some_id in (guide_id, other_guide_id):
            make_guide_rating(guide=db_session.get(Guide, some_id))
            db_session.add(
                GuideReport(guide_id=some_id, user_id=make_user().id)
            )
        db_session.commit()

        page = _press(auth_client, "delete", guide_id)

        assert "Guide deleted." in page
        assert [guide.id for guide in Guide.query] == [other_guide_id]
        for model in (GuideRating, GuideReport):
            assert [row.guide_id for row in model.query] == [other_guide_id]

    def test_guide_of_somebody_else(
        self, auth_client: FlaskClient, other_guide_id: int
    ) -> None:
        """Only the author can delete a guide."""
        page = _press(auth_client, "delete", other_guide_id)

        assert "You can only delete your own guides." in page
        assert Guide.query.count() == 2


class TestReport:
    """Tests for :func:`src.routes.report_guide.report_guide`."""

    def test_only_once(
        self, auth_client: FlaskClient, auth_user, other_guide_id: int
    ) -> None:
        """Users cannot add to the reports by repeating them."""
        first = _press(auth_client, "report", other_guide_id)
        second = _press(auth_client, "report", other_guide_id)

        assert "Guide reported." in first
        assert "You have already reported this guide." in second
        report = GuideReport.query.one()
        assert report.guide_id == other_guide_id
        assert report.user_id == auth_user.id
        assert report.created_at

    def test_double_click(
        self,
        auth_client: FlaskClient,
        auth_user,
        other_guide_id: int,
        run_before_insert: Callable[[str, str], None],
    ) -> None:
        """One of two identical requests must not fail."""
        run_before_insert(
            "guide_reports",
            "INSERT INTO guide_reports (guide_id, user_id)"
            f" VALUES ({other_guide_id}, {auth_user.id})",
        )

        _press(auth_client, "report", other_guide_id)

        assert GuideReport.query.count() == 1

    def test_own_guide(self, auth_client: FlaskClient, guide_id: int) -> None:
        """Authors can delete it instead."""
        page = _press(auth_client, "report", guide_id)

        assert "report your own guide." in page
        assert GuideReport.query.count() == 0

    def test_rate_limit(
        self, auth_client: FlaskClient, other_guide_id: int
    ) -> None:
        """One user cannot report everything."""
        with patch.object(guide_reports, "REPORTS_PER_HOUR", 0):
            page = _press(auth_client, "report", other_guide_id)

        assert "You have reported too many guides." in page
        assert GuideReport.query.count() == 0
