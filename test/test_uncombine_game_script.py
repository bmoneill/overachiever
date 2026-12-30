"""Tests for :mod:`scripts.uncombine_game`."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from scripts import uncombine_game
from src.api.library import LibraryEntry, save_library
from src.helpers.game_matching import combine_titles
from src.helpers.platform import PLATFORM_PSN, PLATFORM_STEAM, PLATFORM_XBOX
from src.models import db
from src.models.title import Title


@pytest.fixture(autouse=True)
def _use_test_app(app):
    """Make the script use the database of the tests."""
    with patch.object(uncombine_game, "app", app):
        yield


@pytest.fixture()
def ids(db_session, make_title) -> list[int]:
    """The IDs of three combined entries, starting with the main one."""
    titles = [
        make_title(name="Halo", platform=platform, platform_title_id="7")
        for platform in (PLATFORM_XBOX, PLATFORM_STEAM, PLATFORM_PSN)
    ]
    for other in titles[1:]:
        combine_titles(titles[0], other)
    db_session.commit()
    return [title.id for title in titles]


def _stored(ids: list[int]) -> list[int | None]:
    """Return the ``combined_into_id`` of each title in the database."""
    db.session.rollback()
    return [db.session.get(Title, i).combined_into_id for i in ids]


def test_one_entry(ids: list[int], capsys) -> None:
    """The other entries stay together."""
    uncombine_game.main([str(ids[1])])

    assert _stored(ids) == [None, None, ids[0]]
    assert "Halo (steam)\nfrom:" in capsys.readouterr().out


def test_main_entry(ids: list[int]) -> None:
    """The next entry takes its place."""
    uncombine_game.main([str(ids[0])])

    assert _stored(ids) == [None, None, ids[1]]


def test_stays_separate(ids: list[int], make_user) -> None:
    """Syncing the entry does not combine it again."""
    uncombine_game.main([str(ids[1])])
    save_library(
        make_user(steam_id="1").id,
        PLATFORM_STEAM,
        "1",
        [LibraryEntry("7", "Halo")],
    )

    assert _stored(ids) == [None, None, ids[0]]


def test_stays_separate_when_it_gets_a_name(make_user, make_title) -> None:
    """Regression test: entries without a name were matched again."""
    xbox = make_title(name="Halo", platform=PLATFORM_XBOX)
    steam = make_title(
        name="Unknown Title", platform=PLATFORM_STEAM, platform_title_id="7"
    )
    combine_titles(xbox, steam)
    db.session.commit()
    ids = [xbox.id, steam.id]
    uncombine_game.main([str(steam.id)])
    save_library(
        make_user(steam_id="1").id,
        PLATFORM_STEAM,
        "1",
        [LibraryEntry("7", "Halo")],
    )

    assert steam.name == "Halo"
    assert _stored(ids) == [None, None]


def test_new_entries_are_not_combined_with_it(make_user, make_title) -> None:
    """Regression test: they were, if it was the oldest with its name."""
    steam = make_title(name="Prey", platform=PLATFORM_STEAM)
    xbox = make_title(name="Prey", platform=PLATFORM_XBOX)
    xbox.combined_into_id = steam.id
    db.session.commit()
    ids = [steam.id, xbox.id]
    uncombine_game.main([str(steam.id)])
    save_library(
        make_user(psn_id="1").id, PLATFORM_PSN, "1", [LibraryEntry("7", "Prey")]
    )

    psn = Title.query.filter_by(platform=PLATFORM_PSN).one()
    assert _stored([*ids, psn.id]) == [None, None, ids[1]]


def test_dry_run(ids: list[int], capsys) -> None:
    """The result is shown but not saved."""
    uncombine_game.main([str(ids[0]), "--dry-run"])

    assert _stored(ids) == [None, ids[0], ids[0]]
    output = capsys.readouterr().out
    assert "Would separate" in output
    assert all(f"  {i}: Halo" in output for i in ids)


def test_errors(ids: list[int], make_title) -> None:
    """Unknown entries, and those that are not combined, are reported."""
    alone = make_title()
    db.session.commit()
    with pytest.raises(SystemExit, match="no game with the ID 999"):
        uncombine_game.main(["999"])
    with pytest.raises(SystemExit, match="not combined"):
        uncombine_game.main([str(alone.id)])
