"""Tests for :mod:`src.helpers.guide_submission`."""

from __future__ import annotations

from typing import Iterator
from unittest.mock import MagicMock, patch

import pytest

from src.helpers import guide_submission
from src.helpers.guide_submission import submit_guide
from src.models import db
from src.models.guide import Guide
from src.models.title import Title

URL = "https://example.com/guide"


@pytest.fixture()
def fetch() -> Iterator[MagicMock]:
    """Replace the metadata fetch so no network request is made."""
    with patch.object(
        guide_submission, "fetch_url_metadata", return_value=(None, None)
    ) as mock:
        yield mock


@pytest.fixture()
def user_id(db_session, make_user) -> int:
    """The ID of a user who submits guides."""
    user = make_user()
    db_session.commit()
    return user.id


@pytest.fixture()
def titles(db_session, make_title) -> list[Title]:
    """Two entries of the same game."""
    main = make_title(name="Halo", platform=1)
    other = make_title(name="Halo", platform=2, combined_into_id=main.id)
    db_session.commit()
    return [main, other]


def test_fetched_texts_are_cut_off(fetch, user_id, titles) -> None:
    """Regression test: up to 1 MB of them was stored."""
    fetch.return_value = ("t" * 5000, "d" * 5000)

    assert submit_guide(Guide(url=URL), user_id, titles[0]) is None

    guide = Guide.query.one()
    assert guide.title == "t" * (Guide.MAX_TITLE_LENGTH - 1) + "…"
    assert guide.description == "d" * (Guide.MAX_DESCRIPTION_LENGTH - 1) + "…"


def test_longest_allowed_input(fetch, user_id, titles) -> None:
    """The limits themselves are still allowed."""
    url = "https://example.com/".ljust(Guide.MAX_URL_LENGTH, "a")
    guide = Guide(url=url, note="n" * Guide.MAX_NOTE_LENGTH)

    assert submit_guide(guide, user_id, titles[0]) is None


def test_duplicate_on_other_platform(fetch, user_id, titles) -> None:
    """All entries of a game show the same guides."""
    assert submit_guide(Guide(url=URL), user_id, titles[0]) is None
    refusal = submit_guide(Guide(url=URL), user_id, titles[1])

    assert refusal and "already been submitted for this game" in refusal
    assert Guide.query.count() == 1


def test_same_link_elsewhere(
    fetch, user_id, titles, make_title, make_achievement
) -> None:
    """One guide can cover several games, and achievements of a game."""
    achievement = make_achievement(title=titles[0])
    other = make_title(name="Portal")
    db.session.commit()

    assert submit_guide(Guide(url=URL), user_id, titles[0]) is None
    assert submit_guide(Guide(url=URL), user_id, other) is None
    assert submit_guide(Guide(url=URL), user_id, titles[0], achievement) is None
    assert Guide.query.count() == 3


def test_double_click(fetch, user_id, titles) -> None:
    """The first request saves its guide while the second one is fetching."""
    raw = db.engine.raw_connection()

    def save_first(_url: str) -> tuple[None, None]:
        """Let the other request finish."""
        raw.execute(
            "INSERT INTO guides (url, platform_id, title_id) VALUES (?, ?, ?)",
            (URL, titles[1].platform, titles[1].platform_title_id),
        )
        raw.commit()
        return None, None

    fetch.side_effect = save_first
    refusal = submit_guide(Guide(url=URL), user_id, titles[0])

    assert refusal and "already been submitted" in refusal
    db.session.commit()
    assert Guide.query.count() == 1


def test_rate_limit(fetch, user_id, titles, make_user) -> None:
    """Regression test: there was none.  Mistakes do not count."""
    other_id = make_user().id
    db.session.commit()
    with patch.object(guide_submission, "GUIDES_PER_HOUR", 2):
        for url in ("nonsense", URL, URL, URL + "/2"):
            submit_guide(Guide(url=url), user_id, titles[0])
        refusal = submit_guide(Guide(url=URL + "/3"), user_id, titles[0])
        allowed = submit_guide(Guide(url=URL + "/4"), other_id, titles[0])

    assert refusal and "too many guides" in refusal
    assert allowed is None
    assert Guide.query.count() == 3
    assert fetch.call_count == 3


def test_database_is_not_locked_during_the_fetch(
    fetch, user_id, titles
) -> None:
    """Other requests could not save anything meanwhile."""

    def check(_url: str) -> tuple[None, None]:
        """Look for an open transaction."""
        connection = db.session.connection().connection.driver_connection
        assert not connection.in_transaction
        return None, None

    fetch.side_effect = check
    assert submit_guide(Guide(url=URL), user_id, titles[0]) is None
    fetch.assert_called_once()
