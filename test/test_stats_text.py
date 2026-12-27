"""Tests for :mod:`src.helpers.stats_text`."""

from __future__ import annotations

import pytest

from src.helpers.stats import PeriodStats
from src.helpers.stats_text import stats_post_text, stats_summary

YEAR = PeriodStats("2025", "2025", [], [])
WEEKS = PeriodStats("14d", "Last 2 weeks", [], [])
SHARED = PeriodStats("7d", "7 days to 2026-06-15", [], [])


@pytest.mark.parametrize(
    "period, counts, is_partial, text",
    [
        (
            YEAR,
            (1200, 1),
            False,
            "In 2025 I unlocked 1,200 achievements and 100% completed 1 game.",
        ),
        (
            WEEKS,
            (1, 0),
            False,
            "In the last 2 weeks I unlocked 1 achievement and 100% completed "
            "0 games.",
        ),
        (
            SHARED,
            (3, 2),
            True,
            "In the 7 days to 2026-06-15 I unlocked at least 3 achievements "
            "and 100% completed at least 2 games.",
        ),
        (
            WEEKS,
            (3, 0),
            True,
            "In the last 2 weeks I unlocked at least 3 achievements.",
        ),
    ],
)
def test_post_text(
    period: PeriodStats, counts: tuple[int, int], is_partial: bool, text: str
) -> None:
    """The post names the period, and does not claim to know all numbers."""
    assert stats_post_text(period, *counts, is_partial) == text


@pytest.mark.parametrize(
    "counts, is_partial, text",
    [
        (
            (0, 0),
            False,
            "2025: 0 achievements unlocked, 0 games 100% completed.",
        ),
        (
            (1200, 1),
            True,
            "2025: at least 1,200 achievements unlocked, at least 1 game "
            "100% completed.",
        ),
        ((3, 0), True, "2025: at least 3 achievements unlocked."),
        ((0, 0), True, "Achievements unlocked and games 100% completed."),
    ],
)
def test_summary(counts: tuple[int, int], is_partial: bool, text: str) -> None:
    """Previews leave out numbers that are only 0 because they are unknown."""
    assert stats_summary(YEAR, *counts, is_partial) == text
