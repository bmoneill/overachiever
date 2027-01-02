"""Queries behind the public home page.

Everything returned here is already visible to anyone on public profile,
game and guide pages.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, or_
from sqlalchemy.orm import aliased, joinedload

from ..models import db
from ..models.achievement import Achievement
from ..models.guide import Guide
from ..models.title import Title
from ..models.user import User
from ..models.user_achievement import UserAchievement
from ..models.user_title import UserTitle
from .clock import utc_now
from .combined_games import platforms_by_game
from .platform import PLATFORM_STEAM
from .time_format import EARLIEST_REAL_UNLOCK, time_ago


# How far ahead of ours the clock of a platform or console may be.
CLOCK_SKEW = timedelta(minutes=5)


@dataclass(frozen=True)
class RecentUnlock:
    """An achievement a player unlocked, and how long ago."""

    username: str
    achievement: Achievement
    when: str


@dataclass(frozen=True)
class PopularGame:
    """A game and the number of Overachiever players who own it."""

    title: Title
    players: int
    platforms: list[str]


@dataclass(frozen=True)
class CommunityStats:
    """Site-wide totals."""

    players: int
    achievements: int
    games: int
    guides: int


def get_recent_unlocks(limit: int = 5) -> list[RecentUnlock]:
    """Return the newest dated unlocks across all players, newest first.

    Unlocks dated in the future are left out, as they would stay on top.
    """
    # Saved times start like this, whichever way they give their time zone.
    latest = (utc_now() + CLOCK_SKEW).strftime("%Y-%m-%dT%H:%M:%S")
    rows = (
        UserAchievement.query.options(
            joinedload(UserAchievement.user),
            joinedload(UserAchievement.achievement).joinedload(
                Achievement.title
            ),
        )
        .filter(
            UserAchievement.time_unlocked > EARLIEST_REAL_UNLOCK,
            UserAchievement.time_unlocked <= latest,
        )
        .order_by(
            UserAchievement.time_unlocked.desc(), UserAchievement.id.desc()
        )
        .limit(limit)
        .all()
    )
    return [
        RecentUnlock(
            username=row.user.username,
            achievement=row.achievement,
            when=time_ago(row.time_unlocked),
        )
        for row in rows
    ]


def get_rarest_unlocks(limit: int = 5) -> list[Achievement]:
    """Return the rarest unlocked achievement of each game, rarest first.

    Achievements without rarity data, or reported as 0%, are left out: 0%
    usually means the platform has no figure yet.
    """
    ranked = (
        db.session.query(
            Achievement.id,
            func.row_number()
            .over(
                partition_by=Title.game_id,
                order_by=(Achievement.rarity, Achievement.id),
            )
            .label("place"),
        )
        .join(Achievement.title)
        .filter(Achievement.rarity > 0)
        .filter(
            Achievement.id.in_(db.session.query(UserAchievement.achievement_id))
        )
        .subquery()
    )
    return (
        Achievement.query.options(joinedload(Achievement.title))
        .join(ranked, ranked.c.id == Achievement.id)
        .filter(ranked.c.place == 1)
        .order_by(Achievement.rarity, Achievement.id)
        .limit(limit)
        .all()
    )


def get_popular_games(limit: int = 6) -> list[PopularGame]:
    """Return the games owned by the most players.

    Steam games without achievements are skipped, as on the games pages.
    """
    main_title = aliased(Title)
    # Players who have a game on several platforms only count once.
    players = func.count(UserTitle.user_id.distinct())  # pylint: disable=not-callable
    rows = (
        db.session.query(main_title, players)
        .join(Title, Title.game_id == main_title.id)
        .join(UserTitle, UserTitle.title_id == Title.id)
        .filter(
            or_(
                Title.platform != PLATFORM_STEAM,
                Title.total_achievements > 0,
            )
        )
        .group_by(main_title.id)
        .order_by(players.desc(), main_title.name)
        .limit(limit)
        .all()
    )
    platforms = platforms_by_game([title for title, _ in rows])
    return [
        PopularGame(title=title, players=count, platforms=platforms[title.id])
        for title, count in rows
    ]


def get_community_stats() -> CommunityStats:
    """Return site-wide totals, counting only verified players."""
    players, achievements = (
        db.session.query(
            func.count(User.id),  # pylint: disable=not-callable
            func.coalesce(func.sum(User.achievement_count), 0),
        )
        .filter(User.email_verified.is_(True))
        .one()
    )
    return CommunityStats(
        players=players,
        achievements=achievements,
        games=Title.query.filter(Title.combined_into_id.is_(None)).count(),
        guides=Guide.query.count(),
    )


def get_top_achievers(limit: int = 5) -> list[User]:
    """Return the players with the most achievements, highest first."""
    return (
        User.query.filter(User.achievement_count > 0)
        .order_by(User.achievement_count.desc())
        .limit(limit)
        .all()
    )


def get_recent_guides(limit: int = 5) -> list[Guide]:
    """Return the most recently submitted guides, newest first."""
    return (
        Guide.query.options(
            joinedload(Guide.user),
            joinedload(Guide.achievement).joinedload(Achievement.title),
            joinedload(Guide.game),
        )
        .order_by(Guide.created_at.desc())
        .limit(limit)
        .all()
    )
