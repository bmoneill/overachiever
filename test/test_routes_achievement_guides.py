"""Tests for submitting guides through ``achievement_guides``."""

from __future__ import annotations

from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import pytest

from src.helpers.platform import PLATFORM_PSN, PLATFORM_STEAM
from src.models.achievement import Achievement
from src.models.guide import Guide

SECRET = "The villain is your brother."


@pytest.mark.parametrize("guide_url", ["https://example.com/guide", ""])
@pytest.mark.parametrize(
    ("platform_id", "slug"), [(PLATFORM_PSN, "psn"), (PLATFORM_STEAM, "steam")]
)
def test_redirect_does_not_reveal_secret(
    auth_client,
    auth_user,
    make_title,
    make_achievement,
    db_session,
    platform_id: int,
    slug: str,
    guide_url: str,
) -> None:
    """The saved description must not appear in the redirect URL."""
    title = make_title(platform=platform_id, platform_title_id="T1")
    make_achievement(
        title=title,
        achievement_id="7",
        description=SECRET,
        locked_description="Hidden.",
    )
    db_session.commit()

    with patch(
        "src.helpers.guide_submission.fetch_url_metadata",
        return_value=(None, None),
    ):
        response = auth_client.post(
            f"/games/{auth_user.username}/{slug}/T1/achievement/7/guides"
            "?achievement_description=Hidden.",
            data={"url": guide_url},
        )

    # Without a URL, the form is shown again.
    assert response.status_code == (302 if guide_url else 200)
    assert SECRET not in response.text
    query = parse_qs(urlparse(response.headers.get("Location", "")).query)
    assert "achievement_description" not in query
    assert SECRET not in str(query)
    assert Guide.query.count() == (1 if guide_url else 0)
    assert Achievement.query.one().description == SECRET


def test_unknown_achievement_is_not_created(
    auth_client, auth_user, db_session
) -> None:
    """Anyone could otherwise add any text to the public list of games."""
    with patch(
        "src.helpers.guide_submission.fetch_url_metadata",
        return_value=(None, None),
    ):
        auth_client.post(
            f"/games/{auth_user.username}/psn/T2/achievement/1/guides"
            "?achievement_description=From+the+link",
            data={"url": "https://example.com/guide"},
        )
    assert Achievement.query.count() == 0
    assert Guide.query.count() == 0
