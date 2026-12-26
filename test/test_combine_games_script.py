"""Tests for :mod:`scripts.combine_games`."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from scripts import combine_games
from src.models import db
from src.models.title import Title


@pytest.fixture(autouse=True)
def _use_test_app(app):
    """Make the script use the database of the tests."""
    with patch.object(combine_games, "app", app):
        yield


@pytest.fixture()
def ids(db_session, make_title) -> list[int]:
    """The IDs of two games."""
    titles = [make_title(name="Halo"), make_title(name="Halo 1", platform=2)]
    db_session.commit()
    return [title.id for title in titles]


def _combined_into(title_id: int) -> int | None:
    """Return the value that is stored in the database."""
    db.session.rollback()
    return db.session.get(Title, title_id).combined_into_id


def test_combines(ids: list[int], capsys) -> None:
    """The second game becomes a part of the first."""
    combine_games.main([str(i) for i in ids])

    assert _combined_into(ids[1]) == ids[0]
    output = capsys.readouterr().out
    assert "Halo (xbox)" in output
    assert "Halo 1 (steam)" in output


def test_dry_run(ids: list[int], capsys) -> None:
    """The result is shown but not saved."""
    combine_games.main([*map(str, ids), "--dry-run"])

    assert _combined_into(ids[1]) is None
    assert "Would combine" in capsys.readouterr().out


def test_errors(ids: list[int]) -> None:
    """Unknown and identical games are reported."""
    with pytest.raises(SystemExit, match="no game with the ID 999"):
        combine_games.main([str(ids[0]), "999"])
    with pytest.raises(SystemExit, match="already belong"):
        combine_games.main([str(ids[0]), str(ids[0])])
