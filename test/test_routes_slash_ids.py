"""Pages of achievements whose platform ID contains slashes."""

from __future__ import annotations

import pytest
from flask import url_for
from flask.testing import FlaskClient

from src.helpers.platform import PLATFORM_STEAM


@pytest.mark.parametrize("achievement_id", ["a/b", "a//b", "/a", "a/"])
@pytest.mark.parametrize(
    "endpoint",
    ["achievement_guides", "public_achievement_guides", "share_achievement"],
)
def test_slash_in_achievement_id(
    app,
    client: FlaskClient,
    make_user,
    make_title,
    make_achievement,
    make_user_title,
    make_user_achievement,
    endpoint: str,
    achievement_id: str,
) -> None:
    """Regression test: these pages were not found."""
    user = make_user(username="alice")
    title = make_title(platform=PLATFORM_STEAM, platform_title_id="42")
    make_user_title(user=user, title=title)
    achievement = make_achievement(title=title, achievement_id=achievement_id)
    make_user_achievement(user=user, achievement=achievement)
    values = {
        "platform": "steam",
        "title_id": "42",
        "achievement_id": achievement_id,
    }
    if endpoint != "public_achievement_guides":
        values["username"] = "alice"
    with app.test_request_context():
        url = url_for(endpoint, _external=False, **values)

    assert client.get(url).status_code == 200
