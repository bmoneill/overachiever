"""
Route of a player's stats.

The page is public, and is also what is shared on X and Facebook.  It only
reads the database and never contacts a platform API.
"""

from __future__ import annotations

from datetime import datetime, timezone

from flask import render_template, request
from flask_login import current_user

from .. import app
from ..api.sync import resolve_xbox_icon_fallbacks
from ..helpers.platform import PLATFORM_ID_MAP
from ..helpers.share import build_share_links, public_url
from ..helpers.stats import (
    get_periods,
    get_shared_period,
    load_achievements_of,
    load_games_of,
    load_history,
    select_period,
)
from ..helpers.stats_text import stats_post_text, stats_summary
from ._helpers import get_user_or_abort


@app.route("/stats/<username>")
def stats(username: str):
    """Show what a player unlocked and completed within a period."""
    target_user = get_user_or_abort(username)
    # Links give the time in whole seconds, and must lead to the same numbers.
    now = datetime.now(timezone.utc).replace(microsecond=0)
    history = load_history(target_user, now)
    periods = get_periods(history)
    key = request.args.get("period")
    shared = get_shared_period(history, key, request.args.get("until"))
    if shared is not None:
        periods.insert(0, shared)
    selected = shared or select_period(periods, key)
    counts = len(selected.unlocks), len(selected.completions)

    unlocks = load_achievements_of(selected.unlocks)
    resolve_xbox_icon_fallbacks([achievement for achievement, _ in unlocks])

    is_own_page = (
        current_user.is_authenticated and current_user.id == target_user.id
    )
    username = target_user.username
    # The text of a post is in the first person, so only players can share
    # their own stats, and only once there is something to tell.
    share = None
    if is_own_page and selected.unlocks:
        share = build_share_links(
            stats_post_text(selected, *counts, history.is_partial),
            public_url(
                "stats", username=username, **selected.fixed_url_args(now)
            ),
        )

    return render_template(
        "stats.html",
        target_user=target_user,
        is_own_page=is_own_page,
        periods=periods,
        selected=selected,
        games=load_games_of(selected.completions),
        unlocks=unlocks,
        is_partial=history.is_partial,
        summary=stats_summary(selected, *counts, history.is_partial),
        share=share,
        page_url=public_url("stats", username=username, **selected.url_args),
        card_url=public_url("static", filename="share-card.png"),
        platform_slugs=PLATFORM_ID_MAP,
    )
