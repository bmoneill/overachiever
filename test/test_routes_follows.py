"""Tests for :mod:`src.routes.follows`."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from flask.testing import FlaskClient


@pytest.fixture()
def network(make_user, make_user_follow, db_session) -> None:
    """``ann`` follows ``ben`` and ``cat``; ``dan`` follows ``ann``."""
    ann, ben, cat, dan = (
        make_user(username=name) for name in ("ann", "ben_x", "cat", "dan")
    )
    make_user_follow(follower=ann, followed=ben)
    make_user_follow(follower=ann, followed=cat)
    make_user_follow(follower=dan, followed=ann)
    db_session.commit()


def names(client: FlaskClient, path: str) -> list[str]:
    """Return the users listed on a page, in order."""
    page = client.get(path).get_data(as_text=True)
    listed = page.split('<ul class="rows">')[-1].split("</ul>")[0]
    found = {
        name: listed.find(f'href="/profile/{name}"')
        for name in ("ann", "ben_x", "cat", "dan")
    }
    return sorted((n for n in found if found[n] >= 0), key=found.get)


def test_followers(client: FlaskClient, network) -> None:
    """Only the users who follow the user are listed."""
    assert names(client, "/profile/ann/followers") == ["dan"]


def test_following_is_newest_first(client: FlaskClient, network) -> None:
    """Only the followed users are listed, the latest one first."""
    assert names(client, "/profile/ann/following") == ["cat", "ben_x"]


@pytest.mark.parametrize(
    ("path", "message"),
    [
        ("/profile/cat/following", "cat isn&#39;t following anyone yet."),
        ("/profile/dan/followers", "dan has no followers yet."),
    ],
)
def test_empty_list(
    path: str, message: str, client: FlaskClient, network
) -> None:
    """An empty list says so."""
    page = client.get(path).get_data(as_text=True)

    assert message.replace("&#39;", "'") in page


@pytest.mark.parametrize("kind", ["followers", "following"])
def test_unknown_user(kind: str, client: FlaskClient) -> None:
    """There is no list for a user who does not exist."""
    assert client.get(f"/profile/nobody/{kind}").status_code == 302


def test_pages(client: FlaskClient, network) -> None:
    """Long lists are split into pages."""
    with patch("src.routes.follows.USERS_PER_PAGE", 1):
        first = client.get("/profile/ann/following").get_data(as_text=True)

        assert "Page 1 of 2" in first
        assert 'href="/profile/ann/following?page=2"' in first
        assert names(client, "/profile/ann/following?page=2") == ["ben_x"]


@pytest.mark.parametrize("page", ["0", "-5", "abc", "99", "9" * 30])
def test_odd_page_numbers(page: str, client: FlaskClient, network) -> None:
    """Page numbers outside the list do not cause errors."""
    response = client.get(f"/profile/ann/following?page={page}")

    assert response.status_code == 200


def test_profile_links_to_lists(client: FlaskClient, network) -> None:
    """The counts on a profile open the lists."""
    page = client.get("/profile/ann").get_data(as_text=True)

    assert 'href="/profile/ann/followers"' in page
    assert 'href="/profile/ann/following"' in page
