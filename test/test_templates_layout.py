"""Tests for the layout shared by every page."""

from __future__ import annotations

import os
import re

import pytest
from flask.testing import FlaskClient

_SRC = os.path.join(os.path.dirname(__file__), "..", "src")


@pytest.mark.parametrize(
    "path", ["/", "/login", "/games", "/guides", "/search"]
)
def test_public_pages_share_layout(client: FlaskClient, path: str) -> None:
    """Every public page has the viewport tag, navigation and main region."""
    html = client.get(path).get_data(as_text=True)

    assert 'name="viewport"' in html
    assert 'id="nav-toggle"' in html
    assert '<main class="page' in html


def test_linked_static_files_exist(client: FlaskClient) -> None:
    """The layout never links to a stylesheet or script that is missing."""
    html = client.get("/games").get_data(as_text=True)
    files = re.findall(r'(?:href|src)="/static/([^"?]+)', html)

    assert files
    for name in files:
        assert os.path.exists(os.path.join(_SRC, "static", name)), name


def test_navigation_when_logged_in(auth_client: FlaskClient) -> None:
    """Logged-in players get their own links and the current page marked."""
    html = auth_client.get("/settings").get_data(as_text=True)

    assert 'href="/games/testuser"' in html
    assert re.search(r'href="/settings"\s+aria-current="page"', html)
    assert 'href="/login"' not in html


@pytest.mark.parametrize("category", ["error", "success", "warning"])
def test_messages_keep_their_category(
    client: FlaskClient, category: str
) -> None:
    """Flashed messages are styled by category on every page."""
    with client.session_transaction() as session:
        session["_flashes"] = [(category, "Something happened")]

    html = client.get("/games").get_data(as_text=True)

    assert f'class="flash {category}"' in html


def test_showcase_hides_progress_without_a_total(
    client: FlaskClient, make_user, make_title, make_pinned_game
) -> None:
    """A pinned game with no known total never reads "0 of 0"."""
    user = make_user(username="alice")
    make_pinned_game(user=user, title=make_title(total_achievements=0))
    make_pinned_game(user=user, title=make_title(total_achievements=10))

    html = client.get("/profile/alice").get_data(as_text=True)

    assert html.count('class="progress"') == 1
