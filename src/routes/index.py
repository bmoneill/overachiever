"""Index route."""

from flask import render_template

from .. import app
from ..api.sync import resolve_xbox_icon_fallbacks
from ..helpers import home_feed
from ..helpers.platform import PLATFORM_ID_MAP
from ._helpers import ALLOW_REGISTRATION


@app.route("/")
def index():
    """
    Render the home page.

    Logged-in users see it too, without the introduction for new visitors.
    """
    recent_unlocks = home_feed.get_recent_unlocks()
    rarest_unlocks = home_feed.get_rarest_unlocks()

    context = {
        "recent_unlocks": recent_unlocks,
        "rarest_unlocks": rarest_unlocks,
        "stats": home_feed.get_community_stats(),
        "popular_games": home_feed.get_popular_games(),
        "top_achievers": home_feed.get_top_achievers(),
        "recent_guides": home_feed.get_recent_guides(),
    }

    # Fill in missing Xbox icons last: it changes loaded rows, which any
    # later query would try to write to the database.
    resolve_xbox_icon_fallbacks(
        [unlock.achievement for unlock in recent_unlocks] + rarest_unlocks
    )

    return render_template(
        "index.html",
        platform_slugs=PLATFORM_ID_MAP,
        allow_registration=ALLOW_REGISTRATION,
        **context,
    )
