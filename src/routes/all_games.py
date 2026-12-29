"""Routes for browsing all games and their achievements.

Provides two public endpoints:

* ``GET /games`` – lists every game in the database together with guide and
  achievement counts.
* ``GET /games/title/<int:title_id>`` – shows all achievements for a single
  game, with per-achievement guide availability.

A game consists of one or more :class:`~src.models.title.Title` rows, one for
each platform it was combined from.
"""

from collections import defaultdict
from typing import Union

from flask import flash, redirect, render_template, url_for
from sqlalchemy import func
from werkzeug.wrappers import Response

from .. import app
from ..api.sync import resolve_xbox_icon_fallbacks
from ..helpers.combined_achievements import (
    CombinedAchievement,
    combine_achievements,
    group_by_name,
    load_achievements,
)
from ..helpers.combined_games import platform_slugs
from ..helpers.manual_icons import preferred_icon
from ..helpers.platform import PLATFORM_ID_MAP
from ..models import db
from ..models.achievement import Achievement
from ..models.guide import Guide
from ..models.title import Title
from ._helpers import MAX_ID

# ---------------------------------------------------------------------------
# GET /games  –  list every title in the database
# ---------------------------------------------------------------------------


@app.route("/games")
def all_games() -> str:
    """Render a page listing every game in the database.

    For each game the response includes:

    * The platforms it is on.
    * The number of :class:`Guide` rows associated with its titles
      (matched on ``platform_id`` and ``title_id``).
    * The number of its achievements.  Those that exist on several platforms
      are counted once.

    The resulting list is sorted alphabetically by game name and passed
    to the ``all_games.html`` template.

    Returns:
        Rendered HTML string.
    """

    # Counted by the database, since there can be thousands of titles.
    guide_counts: dict[tuple[int, str], int] = {
        (platform_id, title_id): count
        for platform_id, title_id, count in Guide.query.with_entities(
            Guide.platform_id,
            Guide.title_id,
            func.count(),  # pylint: disable=not-callable
        ).group_by(Guide.platform_id, Guide.title_id)
    }
    achievement_counts: dict[int, int] = {
        title_id: count
        for title_id, count in Achievement.query.with_entities(
            Achievement.title_id,
            func.count(),  # pylint: disable=not-callable
        ).group_by(Achievement.title_id)
    }

    titles_by_game: dict[int, list[Title]] = defaultdict(list)
    # The main title of each game comes first.
    for title in Title.query.order_by(
        Title.combined_into_id.isnot(None), Title.id
    ):
        titles_by_game[title.game_id].append(title)
    if len(titles_by_game) < sum(map(len, titles_by_game.values())):
        achievement_counts.update(_count_combined_achievements())

    games: list[dict[str, object]] = [
        {
            "id": game_id,
            "name": titles[0].name,
            "platforms": platform_slugs(t.platform for t in titles),
            "image_url": preferred_icon(t.image_url for t in titles),
            "guide_count": sum(
                guide_counts.get((t.platform, t.platform_title_id), 0)
                for t in titles
            ),
            "achievement_count": achievement_counts.get(game_id, 0),
        }
        for game_id, titles in titles_by_game.items()
    ]

    games.sort(key=lambda g: str(g["name"] or "").strip().lower())

    return render_template(
        "all_games.html",
        all_games=games,
        platforms=sorted({slug for g in games for slug in g["platforms"]}),
    )


def _count_combined_achievements() -> dict[int, int]:
    """Return the number of achievements of games with several titles."""
    combined_ids = (
        db.select(Title.combined_into_id)
        .where(Title.combined_into_id.isnot(None))
        .scalar_subquery()
    )
    rows = (
        Achievement.query.join(Achievement.title)
        .with_entities(
            Title.game_id, Achievement.title_id, Achievement.achievement_name
        )
        .filter(Title.game_id.in_(combined_ids))  # pylint: disable=no-member
        .order_by(Achievement.id)
    )
    achievements: dict[int, list] = defaultdict(list)
    for row in rows:
        achievements[row.game_id].append(row)
    return {
        game_id: len(group_by_name(found))
        for game_id, found in achievements.items()
    }


# ---------------------------------------------------------------------------
# GET /games/title/<int:title_id>  –  achievements for a single game
# ---------------------------------------------------------------------------


@app.route(f"/games/title/<int(max={MAX_ID}):title_id>")
def all_game_achievements(title_id: int) -> Union[str, Response]:
    """Render all achievements for the game that *title_id* belongs to.

    If the :class:`Title` does not exist an error is flashed and the
    user is redirected to :func:`all_games`.

    Achievements that exist on several platforms are listed once.  Missing
    Xbox icons are filled in by :func:`resolve_xbox_icon_fallbacks`.

    Args:
        title_id: Primary-key ``id`` of any :class:`Title` of the game.

    Returns:
        Rendered HTML string, or a redirect response on error.
    """

    title: Union[Title, None] = Title.query.get(title_id)

    if title is None:
        flash("Game not found.", "error")
        return redirect(url_for("all_games"))

    titles = title.game_titles()
    main_title = titles[0]
    achievements = load_achievements(titles)
    resolve_xbox_icon_fallbacks(achievements)
    combined: list[CombinedAchievement] = combine_achievements(achievements)

    # Attach per-achievement guide counts ----------------------------------
    guide_counts: dict[int, int] = {
        achievement_id: count
        for achievement_id, count in Guide.query.with_entities(
            Guide.achievement_id,
            func.count(),  # pylint: disable=not-callable
        )
        .join(Guide.achievement)
        .filter(Achievement.title_id.in_([t.id for t in titles]))
        .group_by(Guide.achievement_id)
    }
    for achievement in combined:
        achievement.guide_count = sum(
            guide_counts.get(member_id, 0) for member_id in achievement.ids
        )

    return render_template(
        "all_game_achievements.html",
        achievements=combined,
        game_name=main_title.name,
        platform=PLATFORM_ID_MAP.get(main_title.platform, "unknown"),
        platform_title_id=main_title.platform_title_id,
        platforms=platform_slugs(t.platform for t in titles),
        game_image_url=preferred_icon(t.image_url for t in titles),
    )
