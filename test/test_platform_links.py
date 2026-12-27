"""Tests for the links to the profile pages of linked accounts."""

import pytest
from flask.testing import FlaskClient

from src.helpers.platform import (
    PLATFORM_PSN,
    PLATFORM_STEAM,
    PLATFORM_XBOX,
)
from src.helpers.platform_links import profile_url
from src.models.platform_profile import PlatformProfile
from src.models.user import User


@pytest.mark.parametrize(
    ("platform", "expected"),
    [
        (PLATFORM_XBOX, "https://www.xbox.com/en-US/play/user/Some%20Name"),
        (PLATFORM_STEAM, "https://steamcommunity.com/profiles/123"),
        (PLATFORM_PSN, "https://profile.playstation.com/Some%20Name"),
    ],
)
def test_profile_url(platform: int, expected: str) -> None:
    """Each platform has its own address format."""
    assert profile_url(platform, "123", "Some Name") == expected


def test_name_cannot_change_the_path() -> None:
    """Characters with a meaning in URLs are escaped."""
    url = profile_url(PLATFORM_PSN, "123", "../a?b#c")

    assert url == "https://profile.playstation.com/..%2Fa%3Fb%23c"


def test_profile_page_links_accounts(
    client: FlaskClient, make_user, db_session
) -> None:
    """The linked accounts lead to the pages on the platforms."""
    user: User = make_user(
        display_gamertags=True, xuid="1", steam_id="2", psn_id="3"
    )
    for platform, account_id, name in (
        (PLATFORM_XBOX, "1", "Xbox Name"),
        (PLATFORM_STEAM, "2", "Steam Name"),
        (PLATFORM_PSN, "3", "PSN_Name"),
    ):
        db_session.add(
            PlatformProfile(
                user_id=user.id,
                platform=platform,
                account_id=account_id,
                name=name,
            )
        )
    db_session.commit()

    page = client.get(f"/profile/{user.username}").get_data(as_text=True)

    assert 'href="https://www.xbox.com/en-US/play/user/Xbox%20Name"' in page
    assert 'href="https://steamcommunity.com/profiles/2"' in page
    assert 'href="https://profile.playstation.com/PSN_Name"' in page
