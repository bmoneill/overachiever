"""Queries behind the public home page.

Everything returned here is already visible to anyone on public profile,
game and guide pages.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, or_
from sqlalchemy.orm import joinedload

from ..models import db
from ..models.achievement import Achievement
from ..models.guide import Guide
from ..models.title import Title
from ..models.user import User
from ..models.user_achievement import UserAchievement
from ..models.user_title import UserTitle
from .platform import PLATFORM_STEAM
from .time_format import time_ago

# Platforms report unknown unlock times as dates such as 0001-01-01.
_EARLIEST_REAL_UNLOCK = "1970-01-02"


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


@dataclass(frozen=True)
class CommunityStats:
    """Site-wide totals."""

    players: int
    achievements: int
    games: int
    guides: int


def get_recent_unlocks(limit: int = 5) -> list[RecentUnlock]:
    """Return the newest dated unlocks across all players, newest first."""
    rows = (
        UserAchievement.query.options(
            joinedload(UserAchievement.user),
            joinedload(UserAchievement.achievement).joinedload(
                Achievement.title
            ),
        )
        .filter(UserAchievement.time_unlocked > _EARLIEST_REAL_UNLOCK)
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
                partition_by=Achievement.title_id,
                order_by=(Achievement.rarity, Achievement.id),
            )
            .label("place"),
        )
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
    players = func.count(UserTitle.id)
    rows = (
        db.session.query(Title, players)
        .join(UserTitle, UserTitle.title_id == Title.id)
        .filter(
            or_(
                Title.platform != PLATFORM_STEAM,
                Title.total_achievements > 0,
            )
        )
        .group_by(Title.id)
        .order_by(players.desc(), Title.name)
        .limit(limit)
        .all()
    )
    return [PopularGame(title=title, players=count) for title, count in rows]


def get_community_stats() -> CommunityStats:
    """Return site-wide totals, counting only verified players."""
    players, achievements = (
        db.session.query(
            func.count(User.id),
            func.coalesce(func.sum(User.achievement_count), 0),
        )
        .filter(User.email_verified.is_(True))
        .one()
    )
    return CommunityStats(
        players=players,
        achievements=achievements,
        games=Title.query.count(),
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
        )
        .order_by(Guide.created_at.desc())
        .limit(limit)
        .all()
    )
