"""Guides route."""

from __future__ import annotations

from typing import Any

from flask import render_template
from flask_login import current_user
from sqlalchemy import and_, func
from sqlalchemy.orm import aliased, contains_eager, joinedload

from .. import app
from ..helpers.combined_achievements import (
    combine_achievements,
    load_achievements,
)
from ..helpers.combined_games import (
    guides_of,
    platform_slugs,
    platforms_by_game,
)
from ..helpers.platform import PLATFORM_ID_MAP
from ..models import db
from ..models.achievement import Achievement
from ..models.guide import Guide
from ..models.guide_rating import GuideRating
from ..models.title import Title
from ._helpers import get_platform_or_abort


@app.route("/guides")
def public_guides_index():
    """Public guides index."""
    main_title = aliased(Title)
    rows = (
        db.session.query(main_title, func.count())
        .join(Title, Title.game_id == main_title.id)
        .join(
            Guide,
            and_(
                Title.platform == Guide.platform_id,
                Title.platform_title_id == Guide.title_id,
            ),
        )
        .group_by(main_title.id)
        .order_by(main_title.name)
        .all()
    )
    platforms = platforms_by_game([title.id for title, _ in rows])
    games = [
        {
            "platform_id": title.platform,
            "title_id": title.platform_title_id,
            "game_name": title.name,
            "platforms": platforms[title.id],
            "guide_count": count,
        }
        for title, count in rows
    ]

    return render_template(
        "public_guides_index.html",
        games=games,
        platform_slugs=PLATFORM_ID_MAP,
    )


def _build_guide_ratings(
    guides: list[Any], user_id: int | None
) -> dict[int, dict[str, Any]]:
    """
    Build a mapping of guide_id to rating counts and the current user's vote.

    :param guides: List of Guide objects to compute ratings for.
    :param user_id: ID of the currently authenticated user, or None.
    :return: Dict mapping guide_id to {"up": int, "down": int, "user_vote": bool | None}.
    """
    if not guides:
        return {}

    guide_ids = [g.id for g in guides]

    # Fetch all ratings for the relevant guides in a single query.
    all_ratings = GuideRating.query.filter(
        GuideRating.guide_id.in_(guide_ids)
    ).all()

    counts: dict[int, dict[str, Any]] = {
        gid: {"up": 0, "down": 0, "user_vote": None} for gid in guide_ids
    }
    for r in all_ratings:
        if r.rating:
            counts[r.guide_id]["up"] += 1
        else:
            counts[r.guide_id]["down"] += 1
        if user_id is not None and r.user_id == user_id:
            counts[r.guide_id]["user_vote"] = r.rating

    return counts


@app.route("/guides/<platform>/<title_id>")
def public_game_guides(platform, title_id):
    """Public game guides."""
    platform_id = get_platform_or_abort(platform)

    title_row = Title.find_by_platform(platform_id, title_id)
    titles = title_row.game_titles() if title_row else []
    of_this_game = (
        guides_of(titles)
        if titles
        else and_(Guide.platform_id == platform_id, Guide.title_id == title_id)
    )

    game_guides = (
        Guide.query.filter(of_this_game)
        .filter(Guide.achievement_id.is_(None))
        .options(joinedload(Guide.user))
        .order_by(Guide.id)
        .all()
    )

    achievement_guides = (
        Guide.query.filter(of_this_game)
        .filter(Guide.achievement_id.isnot(None))
        .join(Guide.achievement)
        .options(
            contains_eager(Guide.achievement).joinedload(Achievement.title),
            joinedload(Guide.user),
        )
        .order_by(Achievement.achievement_name, Guide.id)
        .all()
    )

    # Counterparts on other platforms matter even if they have no guides, since
    # they decide which icons are shown and whether the description is secret.
    achievements = {a.id: a for a in load_achievements(titles)}
    achievements.update(
        {
            guide.achievement_id: guide.achievement
            for guide in achievement_guides
        }
    )
    combined_by_id = {
        achievement_id: combined
        for combined in combine_achievements(achievements.values())
        for achievement_id in combined.ids
    }

    groups: dict[int, dict[str, Any]] = {}
    for guide in achievement_guides:
        combined = combined_by_id[guide.achievement_id]
        group = groups.setdefault(
            min(combined.ids),
            {
                "achievement_name": combined.name,
                "achievement_description": combined.description_when_locked,
                "platforms": combined.platforms,
                "guides": [],
            },
        )
        group["guides"].append(guide)

    game_name = titles[0].name if titles else f"Title ID: {title_id}"

    # Compute rating counts and current user's vote for every guide on the page.
    all_guides = game_guides + achievement_guides
    user_id = current_user.id if current_user.is_authenticated else None
    guide_ratings = _build_guide_ratings(all_guides, user_id)

    return render_template(
        "public_game_guides.html",
        game_name=game_name,
        game_guides=game_guides,
        achievement_groups=list(groups.values()),
        platforms=platform_slugs(t.platform for t in titles) or [platform],
        guide_ratings=guide_ratings,
        is_authenticated=current_user.is_authenticated,
    )
