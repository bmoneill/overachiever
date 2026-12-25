"""Tests that secret achievements are only described to those who know them.

The real description is saved as soon as any player has unlocked one.
"""

from __future__ import annotations

import pytest
from flask.testing import FlaskClient

from src.helpers.platform import PLATFORM_PSN, PLATFORM_STEAM, PLATFORM_XBOX
from src.models.achievement import Achievement
from src.models.pinned_achievement import PinnedAchievement
from src.models.user_achievement import UserAchievement

SECRET = "The villain is your brother."
HIDDEN = "Hidden trophy."


@pytest.fixture(params=[(PLATFORM_PSN, "psn"), (PLATFORM_STEAM, "steam")])
def secret(request, make_title, make_achievement, db_session) -> Achievement:
    """A secret achievement that someone has unlocked before."""
    title = make_title(platform=request.param[0], platform_title_id="T1")
    achievement = make_achievement(
        title=title, description=SECRET, locked_description=HIDDEN
    )
    db_session.commit()
    return achievement


def _assert_hidden(page: str) -> None:
    """Check the visible text and the attributes used for searching."""
    assert SECRET.lower() not in page.lower()
    assert HIDDEN in page


def test_title_page(client: FlaskClient, secret: Achievement) -> None:
    """Regression test: the public list described every achievement."""
    _assert_hidden(client.get(f"/games/title/{secret.title_id}").text)


def test_guides_page(
    client: FlaskClient, secret: Achievement, make_guide, db_session
) -> None:
    """Regression test: so did the public list of guides."""
    make_guide(
        achievement=secret, platform_id=secret.platform_id, title_id="T1"
    )
    db_session.commit()

    _assert_hidden(client.get(f"/guides/{secret.platform}/T1").text)


def test_showcase(
    client: FlaskClient, secret: Achievement, make_user, db_session
) -> None:
    """Regression test: pinning an achievement revealed its description."""
    user = make_user(username="alice")
    db_session.add(PinnedAchievement(user_id=user.id, achievement=secret))
    db_session.commit()
    _assert_hidden(client.get("/profile/alice").text)

    db_session.add(UserAchievement(user_id=user.id, achievement=secret))
    db_session.commit()
    assert SECRET in client.get("/profile/alice").text


def test_other_descriptions_are_shown(
    client: FlaskClient, make_title, make_achievement, db_session
) -> None:
    """Xbox has a separate text for locked achievements that is no secret."""
    title = make_title(platform=PLATFORM_XBOX)
    make_achievement(
        title=title, description="You won.", locked_description="Win."
    )
    db_session.commit()

    page = client.get(f"/games/title/{title.id}").text

    assert "You won." in page
    assert 'data-desc="you won."' in page
