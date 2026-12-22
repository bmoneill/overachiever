"""Steam OpenID sign-in and account linking routes."""

import secrets

from flask import abort, flash, redirect, request, session, url_for
from flask_login import current_user

from .. import app
from ..helpers.oauth import steam_enabled
from ..helpers.sso import MODE_KEY, handle_identity
from ..helpers.steam_openid import build_login_url, verify_response

_STATE_KEY = "steam_state"


@app.route("/auth/steam/login")
def steam_login():
    """
    Start the Steam OpenID flow.

    ``?mode=link`` links Steam to the logged-in user (replacing manual
    entry); otherwise Steam is used to sign in or sign up.
    """
    if not steam_enabled():
        abort(404)
    mode = "link" if request.args.get("mode") == "link" else "login"
    if mode == "link" and not current_user.is_authenticated:
        return redirect(url_for("login"))
    if mode == "login" and current_user.is_authenticated:
        return redirect(url_for("my_games"))

    state = secrets.token_urlsafe(16)
    session[_STATE_KEY] = state
    session[MODE_KEY] = mode
    return_to = url_for("steam_callback", state=state, _external=True)
    return redirect(build_login_url(return_to, request.host_url))


@app.route("/auth/steam/callback")
def steam_callback():
    """Verify Steam's assertion, then link, sign in or start signup."""
    if not steam_enabled():
        abort(404)
    expected_state = session.pop(_STATE_KEY, None)
    state = request.args.get("state", "")
    if not expected_state or not secrets.compare_digest(expected_state, state):
        session.pop(MODE_KEY, None)
        flash("Steam sign-in failed. Please try again.", "error")
        return redirect(url_for("login"))

    return_to = url_for("steam_callback", state=state, _external=True)
    steam_id = verify_response(request.args.to_dict(), return_to)
    if steam_id is None:
        session.pop(MODE_KEY, None)
        flash("Steam sign-in failed. Please try again.", "error")
        return redirect(url_for("login"))

    return handle_identity("steam", steam_id)
