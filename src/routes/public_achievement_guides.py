"""Guides of one achievement, at an address that does not name a player."""

from __future__ import annotations

from werkzeug.wrappers import Response

from .. import app
from .games import achievement_guides


@app.route(
    "/guides/<platform>/<title_id>/achievement/<slashed:achievement_id>",
    methods=["GET", "POST"],
)
def public_achievement_guides(
    platform: str, title_id: str, achievement_id: str
) -> str | Response:
    """Show and submit guides for an achievement of any game.

    :param platform: Name of the platform of the achievement.
    :param title_id: The platform's ID of the game.
    :param achievement_id: The platform's ID of the achievement.
    """
    return achievement_guides(None, platform, title_id, achievement_id)
