"""Routes for the lists of a user's followers and of the users they follow."""

from flask import render_template, request

from .. import app
from ..helpers.avatars import get_avatar_urls
from ..models.user import User
from ..models.user_follow import UserFollow
from ._helpers import MAX_ID, get_user_or_abort

USERS_PER_PAGE: int = 50


@app.route("/profile/<username>/followers")
def followers(username: str) -> str:
    """List the users who follow a user."""
    return _follow_list(username, "followers")


@app.route("/profile/<username>/following")
def following(username: str) -> str:
    """List the users a user follows."""
    return _follow_list(username, "following")


def _follow_list(username: str, kind: str) -> str:
    """
    Render one page of a follow list, newest follow first.

    :param username: Whose list to show.
    :param kind: ``followers`` or ``following``.
    """
    target_user = get_user_or_abort(username)

    # The column that names the owner of the list, and the one of the others.
    own, other = UserFollow.followed_id, UserFollow.follower_id
    if kind == "following":
        own, other = other, own

    page = request.args.get("page", 1, type=int)
    # A larger number would not fit into the query.
    page = max(1, min(page, MAX_ID // USERS_PER_PAGE))
    pagination = (
        User.query.join(UserFollow, other == User.id)
        .filter(own == target_user.id)
        .order_by(UserFollow.id.desc())
        .paginate(page=page, per_page=USERS_PER_PAGE, error_out=False)
    )

    return render_template(
        "follow_list.html",
        target_user=target_user,
        kind=kind,
        pagination=pagination,
        avatar_urls=get_avatar_urls(pagination.items),
    )
