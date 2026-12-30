"""
Tests for ``src/static/pagination.js`` and the scripts of the pages that use it.

They run the scripts in Node.js, on the stand-in for a page in ``list_page.js``.
"""

from __future__ import annotations

from typing import Any

import pytest
from page_scripts import run_scripts

PAGE = {"no-results": "", "pagination": "", "page-info": ""}
PAGE |= {"page-prev": "", "page-next": ""}
GAMES = PAGE | {"games-grid": "", "game-search": "", "game-sort": "az"}
GAMES |= {"platform-filter": "all"}
ACHIEVEMENTS = PAGE | {"achievements-container": "", "achievement-search": ""}
HEADERS = {"unlocked-header": "", "locked-header": ""}


def run(
    script: str, page: dict[str, str], cards: list[dict], *steps: list
) -> dict[str, Any]:
    """Return what a page shows after ``steps``, see ``list_page.js``."""
    return run_scripts(
        "list_page.js",
        [page | {"cards": cards}, *steps],
        "../pagination.js",
        script,
    )


def _card(name: str, **attributes: str) -> dict[str, str]:
    """Return the data attributes of a card."""
    return {"data-name": name} | {
        f"data-{key.replace('_', '-')}": value
        for key, value in attributes.items()
    }


def test_many_cards_are_split_into_pages() -> None:
    """The buttons are only shown if there are several pages."""
    cards = [_card(f"{i:02}") for i in range(60)]

    first = run("games.js", GAMES, cards)
    second = run("games.js", GAMES, cards, ["page-next", "click", ""])
    single = run("games.js", GAMES, cards[:50])

    assert first["cards"] == [f"{i:02}" for i in range(50)]
    assert first["info"] == "Page 1 of 2"
    assert "pagination" in first["shown"]
    assert second["cards"] == [f"{i:02}" for i in range(50, 60)]
    assert "pagination" not in single["shown"]


def test_search_without_results() -> None:
    """The message takes the place of the cards."""
    cards = [_card("hades"), _card("halo")]

    found = run("games.js", GAMES, cards, ["game-search", "input", "hal"])
    missing = run("games.js", GAMES, cards, ["game-search", "input", "x"])

    assert found["cards"] == ["halo"]
    assert "no-results" not in found["shown"]
    assert missing["cards"] == []
    assert "no-results" in missing["shown"]


@pytest.mark.parametrize("script", ["games.js", "all-games.js"])
def test_games_by_achievements_and_platform(script: str) -> None:
    """Both lists of games offer this."""
    cards = [
        _card("a", achievements="1", platform="steam"),
        _card("b", achievements="9", platform="steam xbox"),
        _card("c", achievements="5", platform="xbox"),
    ]

    page = run(
        script,
        GAMES,
        cards,
        ["game-sort", "change", "achievements"],
        ["platform-filter", "change", "xbox"],
    )

    assert page["cards"] == ["b", "c"]


def test_games_by_date() -> None:
    """The last played game of a player comes first."""
    cards = [
        _card("a", last_played="2026-01-01"),
        _card("b", last_played="2026-02-01"),
    ]

    page = run("games.js", GAMES, cards, ["game-sort", "change", "last-played"])

    assert page["cards"] == ["b", "a"]


def test_achievements_by_rarity() -> None:
    """Achievements of unknown rarity come last."""
    cards = [_card("a"), _card("b", rarity="50"), _card("c", rarity="3")]
    page = ACHIEVEMENTS | {"achievement-sort": "rarity"}

    result = run("all-game-achievements.js", page, cards)

    assert result["cards"] == ["c", "b", "a"]


def test_achievements_are_grouped_by_date() -> None:
    """The headings are only shown for the order that they belong to."""
    cards = [
        _card("locked", unlocked="0", date=""),
        _card("old", unlocked="1", date="2025-01-01"),
        _card("new", unlocked="1", date="2026-01-01"),
    ]
    page = ACHIEVEMENTS | HEADERS | {"achievement-sort": "date-unlocked"}

    grouped = run("game-achievements.js", page, cards)
    by_name = run(
        "game-achievements.js",
        page,
        cards,
        ["achievement-sort", "change", "az"],
    )
    all_locked = run("game-achievements.js", page, cards[:1])

    assert grouped["cards"] == ["new", "old", "locked"]
    assert HEADERS.keys() <= set(grouped["shown"])
    assert by_name["cards"] == ["locked", "new", "old"]
    assert HEADERS.keys().isdisjoint(by_name["shown"])
    assert HEADERS.keys() & set(all_locked["shown"]) == {"locked-header"}


def test_stats_have_pages() -> None:
    """The list of unlocks has no search or order to choose."""
    cards = [_card(str(i)) for i in range(51)]

    page = run("stats.js", PAGE | {"unlocks": ""}, cards)

    assert len(page["cards"]) == 50
    assert page["info"] == "Page 1 of 2"
