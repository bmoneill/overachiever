"""
API routes for guide ratings (thumbs up / thumbs down).
"""

from __future__ import annotations

from flask import jsonify, request
from flask_login import current_user

from .. import app
from ..helpers.account_deletion import abort_if_deleted
from ..helpers.guide_deletion import abort_if_guide_deleted
from ..helpers.transactions import save
from ..models import db
from ..models.guide import Guide
from ..models.guide_rating import GuideRating
from ._helpers import MAX_ID


@app.route(f"/api/guides/<int(max={MAX_ID}):guide_id>/rate", methods=["POST"])
def rate_guide(guide_id: int):
    """
    Rate a guide with a thumbs up or thumbs down.

    Accepts a JSON body with a ``rating`` key (``true`` for thumbs up,
    ``false`` for thumbs down).  Toggle logic:

    * If the user has no existing vote → create one.
    * If the user's existing vote matches the submitted value → remove it
      (toggle off).
    * If the user's existing vote differs → update it.

    Returns JSON: ``{"up": int, "down": int, "user_vote": true|false|null}``.

    :param guide_id: Primary key of the guide to rate.
    :return: JSON response with updated rating counts and the user's current vote.
    """
    # A redirect to the login page would be of no use to the script.
    if not current_user.is_authenticated:
        return jsonify({"error": "Log in to rate guides."}), 401

    guide = db.session.get(Guide, guide_id)
    if guide is None:
        return jsonify({"error": "Guide not found."}), 404

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(
        payload.get("rating"), bool
    ):
        return jsonify({"error": "Field 'rating' (boolean) is required."}), 400

    new_rating: bool = payload["rating"]
    user_id: int = current_user.id

    def write() -> None:
        """Create, update or remove the user's vote."""
        existing: GuideRating | None = GuideRating.query.filter_by(
            guide_id=guide_id, user_id=user_id
        ).first()

        if existing is None:
            # No prior vote — create one.
            db.session.add(
                GuideRating(
                    guide_id=guide_id, user_id=user_id, rating=new_rating
                )
            )
        elif existing.rating == new_rating:
            # Same value — toggle off (remove vote).
            db.session.delete(existing)
        else:
            # Different value — update vote.
            existing.rating = new_rating
        abort_if_deleted(user_id)
        abort_if_guide_deleted(guide_id)

    save(write)

    up, down = GuideRating.get_counts(guide_id)
    user_vote = GuideRating.get_user_vote(guide_id, user_id)

    return jsonify({"up": up, "down": down, "user_vote": user_vote})
