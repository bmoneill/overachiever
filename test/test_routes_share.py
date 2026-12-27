"""Tests for the public share pages in :mod:`src.routes.share`."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from flask.testing import FlaskClient

from src.api.steam import SteamAchievementAPI
from src.api.sync import sync_title_achievements
from src.helpers.platform import PLATFORM_STEAM, PLATFORM_XBOX
from src.helpers.share import DEFAULT_PUBLIC_BASE_URL

GAME_URL = "/share/alice/steam/42"


@pytest.fixture()
def progress(
    make_user,
    make_title,
    make_achievement,
    make_user_title,
    make_user_achievement,
):
    """A player who unlocked one of the two achievements of a Steam game."""
    user = make_user(username="alice")
    title = make_title(
        name="Hades",
        platform=PLATFORM_STEAM,
        platform_title_id="42",
        total_achievements=2,
    )
    make_user_title(user=user, title=title)
    unlocked = make_achievement(
        title=title,
        achievement_id="owl",
        achievement_name="Night Owl",
        description="The butler did it.",
        locked_description="Keep playing.",
    )
    make_achievement(title=title, achievement_id="other")
    make_user_achievement(user=user, achievement=unlocked)
    return user, title


def test_game_page_has_preview_tags(client: FlaskClient, progress) -> None:
    """The preview of a shared link states the completion."""
    response = client.get(GAME_URL)
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert 'content="alice completed 50% of Hades"' in html
    assert 'content="1 of 2 Steam achievements unlocked."' in html
    assert f'content="{DEFAULT_PUBLIC_BASE_URL}{GAME_URL}"' in html
    assert f"{DEFAULT_PUBLIC_BASE_URL}/static/share-card.png" in html


def test_achievement_page_keeps_secrets(client: FlaskClient, progress) -> None:
    """Visitors may not have unlocked a secret achievement yet."""
    html = client.get(f"{GAME_URL}/achievement/owl").get_data(as_text=True)

    assert "alice unlocked “Night Owl” in Hades" in html
    assert "Keep playing." in html
    assert "The butler did it." not in html


@pytest.mark.parametrize(
    "path",
    [
        "/share/nobody/steam/42",
        "/share/alice/unknown/42",
        "/share/alice/steam/43",
        f"{GAME_URL}/achievement/other",
        f"{GAME_URL}/achievement/missing",
    ],
)
def test_unearned_progress_has_no_page(
    client: FlaskClient, progress, path: str
) -> None:
    """Pages only exist for what a player has unlocked."""
    assert client.get(path).status_code == 404


def test_game_without_unlocks_has_no_page(
    client: FlaskClient, make_user, make_title, make_user_title
) -> None:
    """There is nothing to share before the first unlock."""
    title = make_title(platform=PLATFORM_STEAM, platform_title_id="42")
    make_user_title(user=make_user(username="alice"), title=title)

    assert client.get(GAME_URL).status_code == 404


def test_pages_never_contact_the_platforms(
    client: FlaskClient, progress
) -> None:
    """Preview crawlers must not use up the API quota."""
    with patch("requests.sessions.Session.request") as request:
        client.get(GAME_URL)
        client.get(f"{GAME_URL}/achievement/owl")

    request.assert_not_called()


@pytest.fixture()
def own_game_page(client: FlaskClient, progress, switch_user):
    """Return a function loading the game page, optionally as its player."""

    def _load(logged_in: bool) -> str:
        if logged_in:
            switch_user(client, progress[0])
        with patch("src.routes.games.sync_title_achievements"):
            response = client.get("/games/alice/steam/42")
        return response.get_data(as_text=True)

    return _load


def test_player_gets_share_menus(own_game_page) -> None:
    """The game and each unlocked achievement can be shared."""
    html = own_game_page(logged_in=True)

    # One menu for the game and one for the only unlocked achievement.
    assert html.count('class="share-menu"') == 2
    assert "https://x.com/intent/tweet?text=" in html
    assert "https://www.facebook.com/sharer/sharer.php?u=" in html
    assert (
        'data-copy="I&#39;ve completed 50% of Hades (1/2 achievements) '
        'on Steam."' in html
    )


def test_visitors_get_no_share_menus(own_game_page) -> None:
    """Only players share their own progress."""
    assert 'class="share-menu"' not in own_game_page(logged_in=False)


def test_secret_stays_hidden_after_first_sync_by_its_owner(
    client: FlaskClient,
    db_session,
    make_user,
    make_title,
    make_user_title,
) -> None:
    """The first sync may be by a player who has already unlocked a secret."""
    user = make_user(username="alice", steam_id="1")
    title = make_title(platform=PLATFORM_STEAM, platform_title_id="42")
    make_user_title(user=user, title=title)
    schema = [
        {
            "name": "owl",
            "displayName": "Night Owl",
            "hidden": 1,
            "description": "The butler did it.",
        }
    ]
    with (
        patch.object(
            SteamAchievementAPI, "_fetch_title_schema", return_value=schema
        ),
        patch.object(
            SteamAchievementAPI,
            "_fetch_user_player_achievements",
            return_value={"owl": {"achieved": 1}},
        ),
    ):
        sync_title_achievements(user, PLATFORM_STEAM, "42")

    html = client.get(f"{GAME_URL}/achievement/owl").get_data(as_text=True)

    assert "Hidden achievement." in html
    assert "The butler did it." not in html


def test_uncached_achievements_count_towards_the_total(
    client: FlaskClient, progress, db_session
) -> None:
    """A game with unsaved new achievements must not read as completed."""
    progress[1].total_achievements = 5
    db_session.commit()

    html = client.get(GAME_URL).get_data(as_text=True)

    assert "completed 20% of Hades" in html


def test_share_text_counts_uncached_achievements(
    own_game_page, progress, db_session
) -> None:
    """The post text uses the same total as the share page."""
    progress[1].total_achievements = 5
    db_session.commit()

    assert "completed 20% of Hades (1/5" in own_game_page(logged_in=True)


def test_xbox_achievement_page_keeps_secrets(
    client: FlaskClient,
    make_user,
    make_title,
    make_achievement,
    make_user_title,
    make_user_achievement,
) -> None:
    """An Xbox secret is not given away by its real description."""
    user = make_user(username="alice")
    title = make_title(platform=PLATFORM_XBOX, platform_title_id="42")
    make_user_title(user=user, title=title)
    achievement = make_achievement(
        title=title,
        achievement_id="10",
        description="Win a round on the classic map",
        locked_description="Hidden",
    )
    make_user_achievement(user=user, achievement=achievement)

    html = client.get("/share/alice/xbox/42/achievement/10").get_data(
        as_text=True
    )

    assert 'content="Hidden"' in html
    assert "classic map" not in html
