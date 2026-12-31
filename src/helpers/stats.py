"""
What a player unlocked and completed within a period of time.

The database does not record when a game was completed.  A game counts as
completed if all of its achievements are unlocked, and as completed at the
time of the last of those unlocks.  Every platform's version of a game is
counted on its own.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone

from sqlalchemy import func
from sqlalchemy.orm import joinedload

from ..models.achievement import Achievement
from ..models.title import Title
from ..models.user import User
from ..models.user_achievement import UserAchievement
from ..models.user_title import UserTitle
from .removed_achievements import is_listed_for
from .time_format import EARLIEST_REAL_UNLOCK

# The periods that end now: their key, length and the same in days.
_ROLLING_PERIODS = (
    ("7d", "7 days", 7),
    ("14d", "2 weeks", 14),
    ("30d", "30 days", 30),
)
DEFAULT_PERIOD = "30d"

# How the end of a shared period is written in URLs, always in UTC.
_UNTIL_FORMAT = "%Y%m%dT%H%M%SZ"


@dataclass(frozen=True)
class Unlock:
    """When a player unlocked an achievement."""

    achievement_id: int
    title_id: int
    time: datetime


@dataclass(frozen=True)
class Completion:
    """A game a player has completed, and when."""

    title_id: int
    time: datetime


@dataclass(frozen=True)
class History:
    """
    Everything known about what a player did up to a moment.

    :param now: The moment.
    :param unlocks: The dated unlocks, newest first.
    :param completions: The completed games, newest first.
    :param is_partial: Whether the player's library reports more unlocks than
        are saved.  A game's unlocks are only saved once its page is opened.
    """

    now: datetime
    unlocks: list[Unlock]
    completions: list[Completion]
    is_partial: bool


@dataclass(frozen=True)
class PeriodStats:
    """
    What a player did within one period.

    :param key: Identifies the period in URLs, such as ``7d`` or ``2026``.
    :param label: Name of the period.
    :param unlocks: The unlocks within the period, newest first.
    :param completions: The games completed within it, newest first.
    :param until: When the period ends, if that is neither now nor given by
        the key.
    """

    key: str
    label: str
    unlocks: list[Unlock]
    completions: list[Completion]
    until: datetime | None = None

    @property
    def is_year(self) -> bool:
        """Whether this is a calendar year."""
        return self.key.isdigit()

    @property
    def url_args(self) -> dict[str, str]:
        """The query parameters that lead to this period."""
        if self.until is None:
            return {"period": self.key}
        return {
            "period": self.key,
            "until": self.until.strftime(_UNTIL_FORMAT),
        }

    def fixed_url_args(self, now: datetime) -> dict[str, str]:
        """
        Return query parameters that lead to the same numbers later on.

        Without them, a link to the last 7 days would show other days each
        time it is opened.

        :param now: The moment that periods without an end of their own end at.
        """
        if self.is_year or self.until is not None:
            return self.url_args
        return replace(self, until=now).url_args


def _parse_time(timestamp: str | None, now: datetime) -> datetime | None:
    """
    Return a moment in UTC, or None if it is unknown.

    Moments after ``now`` count as unknown, since nothing can have happened
    then.  The clock of a console may have been wrong, for example.
    """
    if not timestamp or timestamp < EARLIEST_REAL_UNLOCK:
        return None
    try:
        moment = datetime.fromisoformat(timestamp)
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        moment = moment.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None
    return moment if moment <= now else None


def load_history(user: User, now: datetime | None = None) -> History:
    """
    Return all dated unlocks and completed games of a player.

    :param user: The player.
    :param now: The current time, unless given.
    """
    now = now or datetime.now(timezone.utc)
    rows = (
        UserAchievement.query.join(Achievement)
        .with_entities(
            Achievement.id,
            Achievement.title_id,
            UserAchievement.time_unlocked,
        )
        .filter(UserAchievement.user_id == user.id)
        .all()
    )

    unlocks: list[Unlock] = []
    unlocked_counts: dict[int, int] = defaultdict(int)
    last_unlocks: dict[int, datetime] = {}
    for achievement_id, title_id, timestamp in rows:
        # Unlocks without a time still count towards completing a game.
        unlocked_counts[title_id] += 1
        time = _parse_time(timestamp, now)
        if time is None:
            continue
        unlocks.append(Unlock(achievement_id, title_id, time))
        if title_id not in last_unlocks or time > last_unlocks[title_id]:
            last_unlocks[title_id] = time

    totals = _achievement_totals(user.id, list(last_unlocks))
    completions = [
        Completion(title_id, time)
        for title_id, time in last_unlocks.items()
        if unlocked_counts[title_id] >= totals[title_id]
    ]
    unlocks.sort(key=lambda u: (u.time, u.achievement_id), reverse=True)
    completions.sort(key=lambda c: (c.time, c.title_id), reverse=True)
    return History(
        now, unlocks, completions, _is_partial(user, unlocked_counts)
    )


def _is_partial(user: User, saved: dict[int, int]) -> bool:
    """
    Return whether the library of a player reports unlocks that are not saved.

    :param user: The player.
    :param saved: The number of saved unlocks by title ID.
    """
    reported = UserTitle.query.with_entities(
        UserTitle.title_id, UserTitle.current_achievements
    ).filter(UserTitle.user_id == user.id, UserTitle.current_achievements > 0)
    return any(count > saved.get(title_id, 0) for title_id, count in reported)


def _achievement_totals(user_id: int, title_ids: list[int]) -> dict[int, int]:
    """Return the number of achievements of each of the given titles."""
    saved = dict(
        Achievement.query.with_entities(Achievement.title_id, func.count())  # pylint: disable=not-callable
        .filter(Achievement.title_id.in_(title_ids), is_listed_for(user_id))
        .group_by(Achievement.title_id)
        .all()
    )
    reported = Title.query.with_entities(
        Title.id, Title.total_achievements
    ).filter(Title.id.in_(title_ids))
    # The library sync can learn of new achievements before they are saved.
    return {
        title_id: max(saved.get(title_id, 0), total or 0)
        for title_id, total in reported
    }


def _rolling_period(
    history: History, key: str, until: datetime | None = None
) -> PeriodStats:
    """
    Return what a player did in a period of a fixed length.

    :param history: What the player did.
    :param key: The key of one of the rolling periods.
    :param until: When the period ends, unless that is now.
    """
    length, days = next((n, d) for k, n, d in _ROLLING_PERIODS if k == key)
    end = until or history.now
    start = end - timedelta(days=days)
    return PeriodStats(
        key,
        f"{length} to {until:%Y-%m-%d}" if until else f"Last {length}",
        [u for u in history.unlocks if start <= u.time <= end],
        [c for c in history.completions if start <= c.time <= end],
        until,
    )


def get_periods(history: History) -> list[PeriodStats]:
    """
    Return what a player did in each period that can be chosen.

    These are the last 7, 14 and 30 days, followed by the current year and
    every earlier year with an unlock, newest first.  Years are in UTC.
    """
    periods = [_rolling_period(history, key) for key, _, _ in _ROLLING_PERIODS]

    years = {history.now.year} | {u.time.year for u in history.unlocks}
    for year in sorted(years, reverse=True):
        periods.append(
            PeriodStats(
                str(year),
                str(year),
                [u for u in history.unlocks if u.time.year == year],
                [c for c in history.completions if c.time.year == year],
            )
        )

    return periods


def get_shared_period(
    history: History, key: str | None, until: str | None
) -> PeriodStats | None:
    """
    Return the period that a shared link leads to.

    :param history: What the player did.
    :param key: The key of the period in the link.
    :param until: The end of the period in the link.
    :return: The period, or None if the link does not name a valid end or
        leads to a period that does not need one.
    """
    end = _parse_time(until, history.now)
    if end is None or key not in {k for k, _, _ in _ROLLING_PERIODS}:
        return None
    return _rolling_period(history, key, end)


def select_period(periods: list[PeriodStats], key: str | None) -> PeriodStats:
    """Return the period with the key ``key``, or else the default one."""
    by_key = {period.key: period for period in periods}
    return by_key.get(key or DEFAULT_PERIOD, by_key[DEFAULT_PERIOD])


def load_achievements_of(
    unlocks: list[Unlock],
) -> list[tuple[Achievement, datetime]]:
    """Return the achievement and time of each unlock, in the same order."""
    found = {
        achievement.id: achievement
        for achievement in Achievement.query.options(
            joinedload(Achievement.title)
        ).filter(Achievement.id.in_([u.achievement_id for u in unlocks]))
    }
    return [(found[u.achievement_id], u.time) for u in unlocks]


def load_games_of(
    completions: list[Completion],
) -> list[tuple[Title, datetime]]:
    """Return the game and time of each completion, in the same order."""
    found = {
        title.id: title
        for title in Title.query.filter(
            Title.id.in_([c.title_id for c in completions])
        )
    }
    return [(found[c.title_id], c.time) for c in completions]
