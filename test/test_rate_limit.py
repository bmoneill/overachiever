"""Tests for :mod:`src.helpers.rate_limit`."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from src.helpers import rate_limit
from src.helpers.rate_limit import HOUR, allow
from src.models.rate_limit_counter import RateLimitCounter


@pytest.fixture()
def clock(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """Replace the clock with one that only moves when told to."""
    fake = SimpleNamespace(now=1000 * HOUR)
    monkeypatch.setattr(
        rate_limit, "time", SimpleNamespace(time=lambda: fake.now)
    )
    return fake


@pytest.mark.usefixtures("db_session")
class TestAllow:
    """Tests for :func:`allow`."""

    def test_refuses_once_limit_is_reached(
        self, clock: SimpleNamespace
    ) -> None:
        """Exactly ``limit`` uses are allowed per window."""
        assert [allow("a", 3) for _ in range(5)] == [True] * 3 + [False] * 2

    def test_keys_are_independent(self, clock: SimpleNamespace) -> None:
        """Using up one key leaves the others alone."""
        assert allow("a", 1)
        assert not allow("a", 1)
        assert allow("b", 1)

    def test_starts_over_in_next_window(self, clock: SimpleNamespace) -> None:
        """The limit applies to each window separately."""
        assert allow("a", 1)
        clock.now += HOUR - 1
        assert not allow("a", 1)
        clock.now += 1
        assert allow("a", 1)

    def test_expired_counters_are_removed(self, clock: SimpleNamespace) -> None:
        """The table must not grow forever."""
        for key in ("a", "b", "c"):
            allow(key, 1)
        clock.now += HOUR
        allow("d", 1)

        assert [c.key for c in RateLimitCounter.query.all()] == ["d"]
