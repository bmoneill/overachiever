"""Search route."""

from flask import render_template, request

from .. import app
from ..helpers.avatars import get_avatar_urls
from ..models.user import User


@app.route("/search")
def user_search():
    """Search for users with a verified account by Overachiever username."""
    q = request.args.get("q", "").strip()
    results = []
    if q:
        results = (
            User.query.filter(
                # Escaped, since "%" and "_" would match anything.
                User.username.icontains(q, autoescape=True),
                # Nobody has shown yet that they own these accounts.
                User.email_verified.is_(True),
            )
            .order_by(User.username)
            .limit(20)
            .all()
        )
    return render_template(
        "search_results.html",
        query=q,
        results=results,
        avatar_urls=get_avatar_urls(results),
    )
