"""Ratings of the guides on a page."""

from __future__ import annotations

from typing import Any

from ..models.guide import Guide
from ..models.guide_rating import GuideRating


def build_guide_ratings(
    guides: list[Guide], user_id: int | None
) -> dict[int, dict[str, Any]]:
    """
    Build a mapping of guide_id to rating counts and the current user's vote.

    :param guides: List of Guide objects to compute ratings for.
    :param user_id: ID of the currently authenticated user, or None.
    :return: Dict mapping guide_id to
        {"up": int, "down": int, "user_vote": bool | None}.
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
