"""Tests for ``GET /stats/<username>``."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from html import unescape
from urllib.parse import parse_qs, urlsplit

import pytest
from flask.testing import FlaskClient


def _ago(days: int) -> str:
    """Return the timestamp of a moment some days ago."""
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()


@pytest.fixture()
def complete_game(
    db_session, make_title, make_achievement, make_user_achievement
):
    """Return a function that lets a player complete a one-achievement game."""

    def _complete(user, name: str, days: int = 1) -> None:
        title = make_title(name=name, total_achievements=1)
        achievement = make_achievement(
            title=title, achievement_name=f"Beat {name}"
        )
        make_user_achievement(
            user=user, achievement=achievement, time_unlocked=_ago(days)
        )
        db_session.commit()

    return _complete


def test_public_stats(client: FlaskClient, make_user, complete_game) -> None:
    """Anyone can see another player's stats, but not post them as theirs."""
    complete_game(make_user(username="alice"), "Hades")

    page = client.get("/stats/alice").text

    assert "alice’s stats" in page
    assert "Hades" in page
    assert "Beat Hades" in page
    assert "Share stats" not in page


def test_period_filters_the_lists(
    client: FlaskClient, make_user, complete_game
) -> None:
    """Only what happened in the chosen period is listed."""
    alice = make_user(username="alice")
    complete_game(alice, "Recent", days=2)
    complete_game(alice, "Older", days=20)

    week = client.get("/stats/alice?period=7d").text
    month = client.get("/stats/alice?period=30d").text

    assert "Recent" in week and "Older" not in week
    assert "Recent" in month and "Older" in month


def test_share_own_stats(
    auth_client: FlaskClient, auth_user, complete_game
) -> None:
    """Players can share the period they are looking at."""
    complete_game(auth_user, "Hades")

    page = auth_client.get("/stats/testuser?period=7d").text

    assert "Share stats" in page
    assert "https://x.com/intent/tweet?" in page
    assert (
        "In the last 7 days I unlocked 1 achievement and "
        "100% completed 1 game." in page
    )


def test_shared_link_shows_the_same_numbers(
    auth_client: FlaskClient, client: FlaskClient, auth_user, complete_game
) -> None:
    """The posted link names the end of the period, and so does its page."""
    complete_game(auth_user, "Hades")
    page = auth_client.get("/stats/testuser?period=7d").text
    [post] = re.findall(r'https://x\.com/intent/tweet\?[^"]+', page)
    [link] = parse_qs(urlsplit(unescape(post)).query)["url"]

    shared = client.get(urlsplit(link)._replace(scheme="", netloc="").geturl())

    assert re.search(r"/stats/testuser\?period=7d&until=\d{8}T\d{6}Z$", link)
    assert f'property="og:url" content="{link}"' in unescape(shared.text)
    assert re.search(
        r'content="7 days to [\d-]{10}: 1 achievement unlocked, '
        r'1 game 100% completed\."',
        shared.text,
    )


def test_old_shared_link(client: FlaskClient, make_user, complete_game) -> None:
    """Regression test: the shared days were out of the period a week later."""
    alice = make_user(username="alice")
    complete_game(alice, "Shared", days=10)
    complete_game(alice, "Newer", days=2)
    until = datetime.now(timezone.utc) - timedelta(days=8)

    page = client.get(f"/stats/alice?period=7d&until={until:%Y%m%dT%H%M%SZ}")

    assert "Beat Shared" in page.text
    assert "Beat Newer" not in page.text
    [current] = re.findall(
        r'aria-current="page"\s*>\s*<strong>([^<]+)</strong>', page.text
    )
    assert current == f"7 days to {until:%Y-%m-%d}"


def test_games_that_are_not_loaded(
    auth_client: FlaskClient,
    auth_user,
    complete_game,
    make_title,
    make_user_title,
    db_session,
) -> None:
    """Regression test: numbers that were too low were shared as facts."""
    warning = "these numbers may be too low"
    complete_game(auth_user, "Hades")
    assert warning not in auth_client.get("/stats/testuser").text

    make_user_title(user=auth_user, title=make_title(), current_achievements=40)
    db_session.commit()
    page = auth_client.get("/stats/testuser?period=7d").text

    assert page.index(warning) < page.index('class="periods"')
    assert "Last 7 days: at least 1 achievement unlocked, at least" in page
    assert "In the last 7 days I unlocked at least 1 achievement" in page


def test_preview_describes_the_period(
    client: FlaskClient, make_user, complete_game
) -> None:
    """The preview of a shared link gives the numbers."""
    complete_game(make_user(username="alice"), "Hades")

    page = client.get("/stats/alice?period=7d").text

    assert (
        'content="Last 7 days: 1 achievement unlocked, '
        '1 game 100% completed."' in page
    )


def test_nothing_to_share(auth_client: FlaskClient) -> None:
    """An empty period renders, without a share menu."""
    response = auth_client.get("/stats/testuser")

    assert response.status_code == 200
    assert "Nothing unlocked in this period." in response.text
    assert "Share stats" not in response.text


def test_unknown_player(client: FlaskClient) -> None:
    """An unknown player is handled as on the other player pages."""
    assert client.get("/stats/nobody").status_code == 404


def test_links(auth_client: FlaskClient, make_user, db_session) -> None:
    """The navigation leads to your stats, a profile to that player's."""
    make_user(username="alice")
    db_session.commit()

    page = auth_client.get("/profile/alice").text

    assert 'href="/stats/testuser"' in page
    assert 'href="/stats/alice"' in page
    assert 'href="/guides"' not in page


def test_no_stats_link_when_logged_out(client: FlaskClient) -> None:
    """There are no own stats without an account."""
    assert 'href="/stats/' not in client.get("/games").text
