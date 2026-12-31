"""
Public pages for shared progress, and the links that share them.

Visitors and the preview crawlers of X and Facebook open these pages, so they
only read the database and never contact a platform API.  They do not exist
for progress a player has not made.
"""

from __future__ import annotations

from flask import abort, render_template

from .. import app
from ..api.sync import resolve_xbox_icon_fallbacks
from ..helpers.platform import PLATFORM_NAME_MAP
from ..helpers.removed_achievements import is_listed_for
from ..helpers.share import (
    ShareLinks,
    achievement_noun,
    achievement_post_text,
    build_share_links,
    completion_percentage,
    completion_post_text,
    platform_label,
    public_url,
)
from ..models.achievement import Achievement
from ..models.title import Title
from ..models.user import User
from ..models.user_achievement import UserAchievement
from ..models.user_title import UserTitle
from ._helpers import get_user_by_username


def completion_share(
    username: str,
    platform: str,
    title: Title,
    unlocked: int,
    total: int,
) -> ShareLinks:
    """Return the links which share the completion of a game."""
    return build_share_links(
        completion_post_text(title.name, platform, unlocked, total),
        public_url(
            "share_game",
            username=username,
            platform=platform,
            title_id=title.platform_title_id,
        ),
    )


def achievement_share(
    username: str,
    platform: str,
    title: Title,
    achievement: Achievement,
) -> ShareLinks:
    """Return the links which share one unlocked achievement."""
    return build_share_links(
        achievement_post_text(achievement.name, title.name, platform),
        public_url(
            "share_achievement",
            username=username,
            platform=platform,
            title_id=title.platform_title_id,
            achievement_id=achievement.achievement_id,
        ),
    )


def _load_progress(
    username: str, platform: str, title_id: str
) -> tuple[User, Title, int, int]:
    """
    Return the player, game and the numbers of unlocked and all achievements.

    Aborts with a 404 if the player does not have the game, or has not
    unlocked anything in it.
    """
    user = get_user_by_username(username)
    platform_id = PLATFORM_NAME_MAP.get(platform)
    if user is None or platform_id is None:
        abort(404)

    title = Title.find_by_platform(platform_id, title_id)
    if (
        title is None
        or UserTitle.query.filter_by(user_id=user.id, title_id=title.id).first()
        is None
    ):
        abort(404)

    # The library sync can learn of new achievements before they are saved.
    total = max(
        Achievement.query.filter_by(title_id=title.id)
        .filter(is_listed_for(user.id))
        .count(),
        title.total_achievements or 0,
    )
    unlocked = (
        UserAchievement.query.join(Achievement)
        .filter(
            UserAchievement.user_id == user.id,
            Achievement.title_id == title.id,
        )
        .count()
    )
    if not unlocked:
        abort(404)

    return user, title, unlocked, total


@app.route("/share/<username>/<platform>/<title_id>")
def share_game(username: str, platform: str, title_id: str):
    """Show how much of a game a player has completed."""
    user, title, unlocked, total = _load_progress(username, platform, title_id)
    percentage = completion_percentage(unlocked, total)
    noun = achievement_noun(platform)

    return render_template(
        "share.html",
        card_url=public_url("static", filename="share-card.png"),
        username=user.username,
        platform=platform,
        title=title,
        unlocked=unlocked,
        total=total,
        percentage=percentage,
        image_url=title.image_url,
        heading=f"{user.username} completed {percentage}% of {title.name}",
        summary=(
            f"{unlocked} of {total} {platform_label(platform)} "
            f"{'trophies' if noun == 'trophy' else 'achievements'} unlocked."
        ),
        page_url=public_url(
            "share_game",
            username=user.username,
            platform=platform,
            title_id=title.platform_title_id,
        ),
    )


@app.route(
    "/share/<username>/<platform>/<title_id>"
    "/achievement/<slashed:achievement_id>"
)
def share_achievement(
    username: str, platform: str, title_id: str, achievement_id: str
):
    """Show one achievement a player has unlocked."""
    user, title, unlocked, total = _load_progress(username, platform, title_id)

    achievement = Achievement.query.filter_by(
        title_id=title.id, achievement_id=achievement_id
    ).first()
    if (
        achievement is None
        or UserAchievement.query.filter_by(
            user_id=user.id, achievement_id=achievement.id
        ).first()
        is None
    ):
        abort(404)

    resolve_xbox_icon_fallbacks([achievement])
    noun = achievement_noun(platform)
    # Anyone can open this page, so it must not give away a secret.  Xbox
    # secrets show only in that the locked description differs, so that one is
    # preferred on every platform.
    description = (
        achievement.locked_description
        or achievement.description_when_locked
        or f"Secret {noun}."
    )

    return render_template(
        "share.html",
        card_url=public_url("static", filename="share-card.png"),
        username=user.username,
        platform=platform,
        title=title,
        unlocked=unlocked,
        total=total,
        percentage=completion_percentage(unlocked, total),
        image_url=achievement.image_url,
        heading=(
            f"{user.username} unlocked “{achievement.name}” in {title.name}"
        ),
        summary=description,
        page_url=public_url(
            "share_achievement",
            username=user.username,
            platform=platform,
            title_id=title.platform_title_id,
            achievement_id=achievement.achievement_id,
        ),
    )
