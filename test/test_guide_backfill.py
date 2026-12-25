"""Tests for :mod:`src.helpers.guide_backfill`."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from src.helpers.guide_backfill import BackfillResult, backfill_guide_metadata


@pytest.fixture()
def fetch() -> MagicMock:
    """A metadata fetcher that always finds both fields."""
    return MagicMock(return_value=("New title", "New description"))


def test_fills_missing_fields(db_session, make_guide, fetch) -> None:
    """Empty titles and descriptions are filled from the URL."""
    guide = make_guide(title=None, description="")

    result = backfill_guide_metadata(fetch)

    db_session.refresh(guide)
    assert guide.title == "New title"
    assert guide.description == "New description"
    assert result == BackfillResult(updated=1)
    fetch.assert_called_once_with(guide.url)


def test_keeps_existing_values(db_session, make_guide, fetch) -> None:
    """A field that already has a value is not overwritten."""
    guide = make_guide(title="Old title", description=None)

    backfill_guide_metadata(fetch)

    db_session.refresh(guide)
    assert guide.title == "Old title"
    assert guide.description == "New description"


def test_complete_guides_are_not_fetched(
    db_session, make_guide, fetch
) -> None:
    """Guides with both fields are left alone."""
    make_guide(title="Title", description="Description")

    assert backfill_guide_metadata(fetch) == BackfillResult()
    fetch.assert_not_called()


def test_dry_run_writes_nothing(db_session, make_guide, fetch) -> None:
    """A dry run counts updates without applying them."""
    guide = make_guide(title=None, description=None)
    db_session.commit()

    result = backfill_guide_metadata(fetch, dry_run=True)

    db_session.refresh(guide)
    assert guide.title is None
    assert guide.description is None
    assert result == BackfillResult(updated=1)


def test_nothing_found_is_unchanged(db_session, make_guide) -> None:
    """A failed or empty fetch leaves the guide as it was."""
    guide = make_guide(title=None, description=None)

    result = backfill_guide_metadata(MagicMock(return_value=(None, None)))

    assert guide.title is None
    assert result == BackfillResult(unchanged=1)


def test_non_http_url_is_skipped(db_session, make_guide, fetch) -> None:
    """Stored URLs that are not http(s) are never loaded."""
    make_guide(url="javascript:alert(1)", title=None)

    assert backfill_guide_metadata(fetch) == BackfillResult(skipped=1)
    fetch.assert_not_called()
