"""Tests for :mod:`scripts.backfill_platform_profiles`."""

from __future__ import annotations

from typing import Iterator
from unittest.mock import MagicMock, patch

import pytest

from scripts import backfill_platform_profiles as script
from src.helpers.platform_profile_backfill import BackfillResult


@pytest.fixture()
def backfill(app) -> Iterator[MagicMock]:
    """Replace the backfill, and the app of the script."""
    with (
        patch.object(script, "app", app),
        patch.object(script, "backfill_platform_profiles") as mock,
    ):
        yield mock


@pytest.mark.parametrize("arguments", [["--help"], ["--dry-run"]])
def test_nothing_is_stored_by_accident(
    backfill: MagicMock, arguments: list[str]
) -> None:
    """Regression test: every argument was ignored, including --help."""
    with pytest.raises(SystemExit):
        script.main(arguments)

    backfill.assert_not_called()


def test_result_is_printed(backfill: MagicMock, capsys) -> None:
    """Failures are only mentioned if there are any."""
    backfill.return_value = BackfillResult(saved=3)
    script.main([])
    assert capsys.readouterr().out == "Stored 3 profiles.\n"

    backfill.return_value = BackfillResult(saved=1, failed=2)
    script.main([])
    assert "2 requests failed" in capsys.readouterr().out
