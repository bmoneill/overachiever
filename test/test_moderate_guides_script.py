"""Tests for :mod:`scripts.moderate_guides`."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from scripts import moderate_guides
from src.models import db
from src.models.guide import Guide
from src.models.guide_report import GuideReport


@pytest.fixture(autouse=True)
def _use_test_app(app):
    """Make the script use the database of the tests."""
    with patch.object(moderate_guides, "app", app):
        yield


@pytest.fixture()
def ids(db_session, make_guide, make_title, make_user) -> list[int]:
    """The IDs of guides with 1, 2 and 0 reports."""
    make_title(name="Portal", platform=2, platform_title_id="400")
    author = make_user(username="writer")
    guides = [
        make_guide(
            user=author, platform_id=2, title_id="400", achievement_id=None
        )
        for _ in range(3)
    ]
    for guide, reports in zip(guides, (1, 2, 0)):
        for _ in range(reports):
            db_session.add(
                GuideReport(guide_id=guide.id, user_id=make_user().id)
            )
    db_session.commit()
    return [guide.id for guide in guides]


def _reports(guide_id: int) -> int:
    """Return how many reports of a guide are stored."""
    db.session.rollback()
    return GuideReport.query.filter_by(guide_id=guide_id).count()


def test_list(ids: list[int], capsys) -> None:
    """Guides with most reports come first, those without are left out."""
    moderate_guides.main(["list"])

    output = capsys.readouterr().out
    headings = [x for x in output.splitlines() if x.startswith("Guide")]
    assert [x.split(", last")[0] for x in headings] == [
        f"Guide {ids[1]}, reports: 2",
        f"Guide {ids[0]}, reports: 1",
    ]
    assert "Portal (steam)" in output
    assert "writer" in output


def test_nothing_reported(db_session, capsys) -> None:
    """An empty list is explained."""
    moderate_guides.main(["list"])

    assert "No guides have been reported." in capsys.readouterr().out


def test_control_characters_are_not_printed(
    ids: list[int], db_session, capsys
) -> None:
    """Users could otherwise change what the terminal shows."""
    db_session.get(Guide, ids[0]).note = "\x1b[2J" + "n" * 5000
    db_session.commit()

    moderate_guides.main(["list"])

    output = capsys.readouterr().out
    assert "\x1b" not in output
    assert "?[2Jnnn" in output
    assert "n" * Guide.MAX_NOTE_LENGTH not in output


def test_remove(ids: list[int], capsys) -> None:
    """The guide is gone together with its reports."""
    moderate_guides.main(["remove", str(ids[1])])

    assert _reports(ids[1]) == 0
    assert _reports(ids[0]) == 1
    assert {guide.id for guide in Guide.query} == {ids[0], ids[2]}
    assert "Removed." in capsys.readouterr().out


def test_dry_run(ids: list[int], capsys) -> None:
    """The guide is shown but not deleted."""
    moderate_guides.main(["remove", str(ids[1]), "--dry-run"])

    assert _reports(ids[1]) == 2
    assert Guide.query.count() == 3
    output = capsys.readouterr().out
    assert "Would remove" in output
    assert "Portal (steam)" in output


def test_dismiss(ids: list[int], capsys) -> None:
    """The guide stays, but is no longer listed."""
    moderate_guides.main(["dismiss", str(ids[1])])

    assert _reports(ids[1]) == 0
    assert _reports(ids[0]) == 1
    assert Guide.query.count() == 3
    assert "Dismissed reports: 2" in capsys.readouterr().out


@pytest.mark.parametrize("command", ["remove", "dismiss"])
def test_unknown_guide(db_session, command: str) -> None:
    """A wrong ID is reported."""
    with pytest.raises(SystemExit, match="no guide with the ID 999"):
        moderate_guides.main([command, "999"])
