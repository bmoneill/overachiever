"""Game and achievement routes.

Every route follows a **sync-then-query** pattern:

1. Call a function in :mod:`src.api.sync` to pull fresh data from the
   external platform API and persist it to the local database.
2. Query the database for the data the template needs.

No raw API response dicts are touched inside this module.
"""

from html import unescape
from typing import Any

from bs4 import BeautifulSoup
from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func
from sqlalchemy.orm import contains_eager, joinedload

from .. import app
from ..api.achievement_api import AchievementAPIError
from ..api.sync import (
    load_title_achievements,
    sync_title_achievements,
    sync_user_games,
)
from ..helpers.account_deletion import abort_if_deleted
from ..helpers.combined_achievements import (
    combine_achievements,
    find_combined,
)
from ..helpers.combined_games import guides_of, platform_slugs
from ..helpers.library_games import combine_library
from ..helpers.manual_icons import preferred_icon
from ..helpers.platform import PLATFORM_ID_MAP
from ..helpers.platform_profiles import ACCOUNT_COLUMNS
from ..helpers.safe_fetch import fetch_public_text
from ..helpers.share import ShareLinks
from ..helpers.url_validation import is_http_url
from ..models import db
from ..models.achievement import Achievement
from ..models.guide import Guide
from ..models.guide_rating import GuideRating
from ..models.pinned_achievement import PinnedAchievement
from ..models.pinned_game import PinnedGame
from ..models.title import Title
from ..models.user_title import UserTitle
from ._helpers import (
    MAX_ID,
    get_platform_or_abort,
    get_title_or_abort,
    get_user_by_username,
    get_user_or_abort,
)
from .share import achievement_share, completion_share

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _build_guide_ratings(
    guides: list[Any], user_id: int | None
) -> dict[int, dict[str, Any]]:
    """Build a mapping of guide_id to rating counts and the current user's vote.

    Args:
        guides: List of Guide objects to compute ratings for.
        user_id: ID of the currently authenticated user, or None.

    Returns:
        Dict mapping guide_id to {"up": int, "down": int, "user_vote": bool | None}.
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


def find_other_platform_titles(
    game_name: str,
    exclude_platform_id: int,
) -> list[dict]:
    """Find Title records for the same game on other platforms.

    Searches by exact game name (case-insensitive) and excludes the
    given platform so the caller's current platform is not included.

    Args:
        game_name: Display name of the game to search for.
        exclude_platform_id: Platform integer to exclude from results.

    Returns:
        A list of dicts, each with ``"title"``
        (:class:`~src.models.title.Title`) and ``"platform_slug"`` (str).
    """
    titles = Title.query.filter(
        func.lower(Title.name) == func.lower(game_name),
        Title.platform != exclude_platform_id,
    ).all()
    return [
        {
            "title": t,
            "platform_slug": PLATFORM_ID_MAP.get(t.platform, "unknown"),
        }
        for t in titles
    ]


def find_other_platform_achievement_entries(
    game_name: str,
    achievement_name: str,
    exclude_platform_id: int,
) -> list[dict]:
    """Find other-platform (title, achievement) pairs by game and achievement name.

    For each other-platform title that matches ``game_name``, attempts to
    locate an achievement whose name matches ``achievement_name``.

    Args:
        game_name: Display name of the game.
        achievement_name: Name of the achievement to search for.
        exclude_platform_id: Platform integer to exclude from results.

    Returns:
        A list of dicts with ``"title"``, ``"platform_slug"``, and
        ``"achievement"`` (may be ``None`` if no matching achievement was
        found on that platform).
    """
    titles = Title.query.filter(
        func.lower(Title.name) == func.lower(game_name),
        Title.platform != exclude_platform_id,
    ).all()

    entries = []
    for t in titles:
        ach = Achievement.query.filter(
            Achievement.title_id == t.id,
            func.lower(Achievement.achievement_name)
            == func.lower(achievement_name),
        ).first()
        entries.append(
            {
                "title": t,
                "platform_slug": PLATFORM_ID_MAP.get(t.platform, "unknown"),
                "achievement": ach,
            }
        )
    return entries


def fetch_url_metadata(url: str) -> tuple[str | None, str | None]:
    """Fetch the title and description from a URL's HTML meta tags.

    Extracts metadata from Open Graph tags with fallbacks to standard HTML
    meta tags. HTML entities are decoded and whitespace is normalized.

    The URL comes from users, so it is only fetched if it is on the public
    internet (see :mod:`src.helpers.safe_fetch`).

    Args:
        url: The URL to fetch metadata from.

    Returns:
        A tuple of (title, description), where each may be None if not found.
    """
    title = None
    description = None
    try:
        soup = BeautifulSoup(fetch_public_text(url), "html.parser")

        # Title: prefer Open Graph, fall back to <title>
        og_title = soup.find("meta", property="og:title")
        if og_title and og_title.get("content"):
            title = og_title["content"].strip()
        elif soup.title and soup.title.string:
            title = soup.title.string.strip()

        # Description: prefer Open Graph, fall back to <meta name="description">
        og_desc = soup.find("meta", property="og:description")
        if og_desc and og_desc.get("content"):
            description = og_desc["content"].strip()
        else:
            meta_desc = soup.find("meta", attrs={"name": "description"})
            if meta_desc and meta_desc.get("content"):
                description = meta_desc["content"].strip()

        # Decode HTML entities and normalize whitespace
        if title:
            title = unescape(title)
        if description:
            # Decode HTML entities and normalize whitespace
            description = unescape(description)
            # Replace multiple whitespace with single space
            description = " ".join(description.split())
    except Exception:
        logger = app.logger
        logger.exception("Error fetching URL metadata for %s", url)

    return title, description


# ---------------------------------------------------------------------------
# Game list route
# ---------------------------------------------------------------------------


@app.route("/games/<username>")
def games(username: str):
    """Show the list of games a player owns across all linked platforms."""
    if (
        username.isdecimal()
        and len(username) <= len(str(MAX_ID))
        and get_user_by_username(username) is None
    ):
        # Titles used to have this address, which kept users with such a name
        # from seeing their games.
        return redirect(url_for("all_game_achievements", title_id=username))

    target_user = get_user_or_abort(username)

    # 1. Sync from external APIs → DB
    errors = sync_user_games(target_user)
    for error in errors:
        flash(error, "error")

    # 2. Query DB
    user_titles = (
        UserTitle.query.filter_by(user_id=target_user.id)
        .join(UserTitle.title)
        .options(contains_eager(UserTitle.title))
        .all()
    )

    library = combine_library(user_titles)
    return render_template(
        "games.html",
        all_games=library,
        platforms=sorted({slug for g in library for slug in g.platforms}),
        username=target_user.username,
        is_own_page=(
            current_user.is_authenticated and current_user.id == target_user.id
        ),
        has_linked_account=any(
            getattr(target_user, column) for column in ACCOUNT_COLUMNS.values()
        ),
        sync_failed=bool(errors),
    )


# ---------------------------------------------------------------------------
# Achievement routes
# ---------------------------------------------------------------------------


def _owned_titles(title: Title, user_id: int) -> list[Title]:
    """Return the titles of a game that a user has in their library."""
    titles = title.game_titles()
    owned = {
        title_id
        for (title_id,) in UserTitle.query.with_entities(
            UserTitle.title_id
        ).filter(
            UserTitle.user_id == user_id,
            UserTitle.title_id.in_([t.id for t in titles]),
        )
    }
    return [t for t in titles if t.id in owned]


def _share_best_completion(
    username: str, titles: list[Title], achievements: list[Achievement]
) -> ShareLinks:
    """Return the links that share a game, on the platform with most progress.

    Args:
        username: The player.
        titles: The titles of the game that the player has.
        achievements: Their achievements, as returned by
            :func:`load_title_achievements`.  At least one must be unlocked.
    """
    progress: list[tuple[Title, int, int]] = []
    for title in titles:
        own = [a for a in achievements if a.title_id == title.id]
        # The library sync can learn of new achievements before they are
        # saved, for instance if syncing the achievements failed.
        total = max(len(own), title.total_achievements or 0)
        progress.append((title, sum(a.unlocked for a in own), total))

    title, unlocked, total = max(
        progress, key=lambda entry: entry[1] / entry[2] if entry[2] else 0
    )
    platform = PLATFORM_ID_MAP.get(title.platform, "unknown")
    return completion_share(username, platform, title, unlocked, total)


@app.route("/games/<username>/<platform>/<title_id>")
def game_achievements(username: str, platform: str, title_id: str):
    """Show unlocked and locked achievements for a specific game.

    This includes the player's achievements on all other platforms that the
    game was combined from.
    """
    target_user = get_user_or_abort(username)
    platform_id = get_platform_or_abort(platform)

    # Only look up games the player is known to have.  Otherwise made-up title
    # IDs could be used to send any number of requests to the platform API.
    db_title = Title.find_by_platform(platform_id, title_id)
    titles = _owned_titles(db_title, target_user.id) if db_title else []
    if db_title not in titles:
        flash("This game was not found in the player's library.", "error")
        return redirect(url_for("games", username=target_user.username))

    # 1. Sync from API → DB (errors are non-fatal; we fall back to cache)
    for title in titles:
        try:
            sync_title_achievements(
                target_user, title.platform, title.platform_title_id
            )
        except AchievementAPIError as exc:
            flash(f"API unavailable ({exc}). Showing cached data.", "error")

    # 2. Query DB
    # The sync may have found out that some titles are a different game.
    titles = _owned_titles(db_title, target_user.id)
    loaded: list[Achievement] = []
    for title in titles:
        for part in load_title_achievements(
            target_user.id, title.platform, title.platform_title_id
        ):
            loaded.extend(part)
    # Other pages use this order as well.  It decides which achievements are
    # paired if several have the same name.
    loaded.sort(key=lambda achievement: achievement.id)
    achievements = combine_achievements(loaded)

    # Showcase helpers (all DB queries)
    is_own_page = (
        current_user.is_authenticated and current_user.id == target_user.id
    )

    game_is_pinned = False
    pinned_game_count = 0
    pinned_achievement_count = 0

    if is_own_page:
        pinned_game_count = PinnedGame.query.filter_by(
            user_id=current_user.id,
        ).count()

        game_is_pinned = (
            PinnedGame.query.filter_by(
                user_id=current_user.id,
            )
            .filter(PinnedGame.title_id.in_([title.id for title in titles]))
            .first()
            is not None
        )

        pinned_ids = {
            achievement_id
            for (achievement_id,) in PinnedAchievement.query.with_entities(
                PinnedAchievement.achievement_id
            ).filter_by(user_id=current_user.id)
        }
        pinned_achievement_count = len(pinned_ids)
        for achievement in achievements:
            achievement.pinned = not pinned_ids.isdisjoint(achievement.ids)

    unlocked = [a for a in achievements if a.unlocked]

    # Players can share their own progress once they have unlocked something.
    game_share = None
    achievement_shares = {}
    if is_own_page and unlocked:
        game_share = _share_best_completion(
            target_user.username, titles, loaded
        )
        # Shared pages are about one platform: one it was unlocked on.
        achievement_shares = {
            a.source.id: achievement_share(
                target_user.username,
                a.source.platform,
                a.source.title,
                a.source,
            )
            for a in unlocked
        }

    return render_template(
        "game_achievements.html",
        unlocked=unlocked,
        locked=[a for a in achievements if not a.unlocked],
        game_name=db_title.name,
        username=target_user.username,
        title_id=title_id,
        platform=platform,
        platform_id=platform_id,
        platforms=platform_slugs(title.platform for title in titles),
        game_image_url=preferred_icon(t.image_url for t in titles) or "",
        is_own_page=is_own_page,
        game_is_pinned=game_is_pinned,
        pinned_game_count=pinned_game_count,
        pinned_achievement_count=pinned_achievement_count,
        game_share=game_share,
        achievement_shares=achievement_shares,
    )


# ---------------------------------------------------------------------------
# Guide routes
# ---------------------------------------------------------------------------


@app.route(
    "/games/<username>/<platform>/<title_id>/guides",
    methods=["GET", "POST"],
)
def game_guides(username: str, platform: str, title_id: str):
    """Show and submit guides for a game (not tied to a specific achievement)."""
    platform_id = get_platform_or_abort(platform)
    game_title = get_title_or_abort(platform_id, title_id)
    game_name = game_title.name

    if request.method == "POST":
        if not current_user.is_authenticated:
            flash("You must be logged in to submit a guide.", "error")
            return redirect(url_for("login"))
        url = request.form.get("url", "").strip()
        note = request.form.get("note", "").strip()
        if not url:
            flash("Please provide a URL.", "error")
        elif not is_http_url(url):
            flash("Please provide a valid http or https URL.", "error")
        else:
            title, description = fetch_url_metadata(url)
            guide = Guide(
                url=url,
                title=title,
                description=description,
                note=note or None,
                platform_id=platform_id,
                title_id=title_id,
                achievement_id=None,
                user_id=current_user.id,
            )
            db.session.add(guide)
            abort_if_deleted(current_user.id)
            db.session.commit()
            flash("Guide submitted!", "success")
        return redirect(
            url_for(
                "game_guides",
                username=username,
                platform=platform,
                title_id=title_id,
            )
        )

    guides = (
        Guide.query.filter(guides_of(game_title.game_titles()))
        .filter(Guide.achievement_id.is_(None))
        .options(joinedload(Guide.user))
        .all()
    )

    # Guides are shared by all titles of the same game.
    other_platform_titles = [
        entry
        for entry in find_other_platform_titles(game_name, platform_id)
        if entry["title"].game_id != game_title.game_id
    ]

    # Compute rating counts and current user's vote for every guide on the page.
    user_id = current_user.id if current_user.is_authenticated else None
    guide_ratings = _build_guide_ratings(guides, user_id)

    return render_template(
        "game_guides.html",
        guides=guides,
        game_name=game_name,
        username=username,
        title_id=title_id,
        platform=platform,
        other_platform_titles=other_platform_titles,
        platforms=platform_slugs(
            title.platform for title in game_title.game_titles()
        ),
        guide_ratings=guide_ratings,
        is_authenticated=current_user.is_authenticated,
    )


@app.route(
    "/games/<username>/<platform>/<title_id>/achievement/<achievement_id>/guides",
    methods=["GET", "POST"],
)
def achievement_guides(
    username: str | None,
    platform: str,
    title_id: str,
    achievement_id: str,
):
    """Show and submit guides for a specific achievement.

    ``username`` is the player whose game the visitor came from.  It is None
    on the page that :func:`public_achievement_guides` serves.
    """
    endpoint = "achievement_guides" if username else "public_achievement_guides"
    platform_id = get_platform_or_abort(platform)
    game_title = get_title_or_abort(platform_id, title_id)
    game_name = game_title.name

    db_ach = Achievement.find_by_platform(platform_id, title_id, achievement_id)
    if db_ach is None:
        flash("Achievement not found.", "error")
        return redirect(
            url_for(
                "game_guides" if username else "public_game_guides",
                username=username,
                platform=platform,
                title_id=title_id,
            )
        )
    achievement_name = db_ach.achievement_name
    combined = find_combined(db_ach, game_title.game_titles())

    if request.method == "POST":
        if not current_user.is_authenticated:
            flash("You must be logged in to submit a guide.", "error")
            return redirect(url_for("login"))
        url = request.form.get("url", "").strip()
        note = request.form.get("note", "").strip()
        if not url:
            flash("Please provide a URL.", "error")
        elif not is_http_url(url):
            flash("Please provide a valid http or https URL.", "error")
        else:
            title, description = fetch_url_metadata(url)

            ach_pk = db_ach.id

            existing = Guide.query.filter(
                Guide.url == url, Guide.achievement_id.in_(combined.ids)
            ).first()

            if existing:
                flash(
                    "A guide with that URL has already been submitted "
                    "for this achievement.",
                    "error",
                )
            else:
                guide = Guide(
                    url=url,
                    title=title,
                    description=description,
                    note=note or None,
                    platform_id=platform_id,
                    title_id=title_id,
                    achievement_id=ach_pk,
                    user_id=current_user.id,
                )
                db.session.add(guide)
                abort_if_deleted(current_user.id)
                db.session.commit()
                flash("Guide submitted!", "success")

        return redirect(
            url_for(
                endpoint,
                username=username,
                platform=platform,
                title_id=title_id,
                achievement_id=achievement_id,
            )
        )

    guides = (
        Guide.query.filter(Guide.achievement_id.in_(combined.ids))
        .options(joinedload(Guide.user))
        .all()
    )

    # Guides are shared by all titles of the same game.
    other_platform_entries = [
        entry
        for entry in find_other_platform_achievement_entries(
            game_name, achievement_name, platform_id
        )
        if entry["title"].game_id != game_title.game_id
    ]

    # Compute rating counts and current user's vote for every guide on the page.
    user_id = current_user.id if current_user.is_authenticated else None
    guide_ratings = _build_guide_ratings(guides, user_id)

    return render_template(
        "achievement_guides.html",
        guides=guides,
        game_name=game_name,
        achievement_name=achievement_name,
        username=username,
        endpoint=endpoint,
        back_url=(
            url_for(
                "game_achievements",
                username=username,
                platform=platform,
                title_id=title_id,
            )
            if username
            else url_for("all_game_achievements", title_id=game_title.id)
        ),
        title_id=title_id,
        achievement_id=achievement_id,
        platform=platform,
        other_platform_entries=other_platform_entries,
        platforms=combined.platforms,
        guide_ratings=guide_ratings,
        is_authenticated=current_user.is_authenticated,
    )
