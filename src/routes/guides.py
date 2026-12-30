"""Guides route."""

from __future__ import annotations

from typing import Any

from flask import render_template, request, url_for
from flask_login import current_user
from sqlalchemy import and_
from sqlalchemy.orm import contains_eager, joinedload
from werkzeug.wrappers import Response

from .. import app
from ..helpers.combined_achievements import (
    combine_achievements,
    load_achievements,
)
from ..helpers.combined_games import guides_of, platform_slugs
from ..helpers.guide_ratings import build_guide_ratings
from ..models.achievement import Achievement
from ..models.guide import Guide
from ..models.title import Title
from ._guide_helpers import handle_guide_form
from ._helpers import get_platform_or_abort, get_title_or_abort


@app.route("/guides/<platform>/<title_id>", methods=["GET", "POST"])
def public_game_guides(platform: str, title_id: str) -> str | Response:
    """
    Show all guides for a game, and submit those for no specific achievement.

    :param platform: Name of the platform of the game.
    :param title_id: The platform's ID of the game.
    """
    platform_id = get_platform_or_abort(platform)
    page_url = url_for(
        "public_game_guides", platform=platform, title_id=title_id
    )

    draft = Guide()
    if request.method == "POST":
        game_title = get_title_or_abort(platform_id, title_id)
        result = handle_guide_form(page_url, game_title)
        if isinstance(result, Response):
            return result
        draft = result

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
    guide_ratings = build_guide_ratings(all_guides, user_id)

    return render_template(
        "public_game_guides.html",
        game_name=game_name,
        game_guides=game_guides,
        achievement_groups=list(groups.values()),
        platforms=platform_slugs(t.platform for t in titles) or [platform],
        guide_ratings=guide_ratings,
        user_id=user_id,
        page_url=page_url,
        # Guides can only be submitted for games that are known.
        can_submit=user_id is not None and title_row is not None,
        draft=draft,
        is_authenticated=current_user.is_authenticated,
    )
