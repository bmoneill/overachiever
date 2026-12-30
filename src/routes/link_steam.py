"""Routes for linking a Steam account by signing in through Steam."""

import secrets

from flask import flash, redirect, request, session, url_for
from flask_login import current_user, login_required

from .. import app
from ..api.steam_openid import (
    SteamOpenIDError,
    build_login_url,
    verify_login,
)
from ..helpers.account_link import claim_account
from ..helpers.platform import PLATFORM_STEAM
from ..helpers.platform_profiles import save_profile
from ..helpers.share import public_url

_SESSION_KEY = "steam_link"


@app.route("/settings/steam/link", methods=["POST"])
@login_required
def steam_link():
    """Send the user to Steam to prove which account they own."""
    if current_user.steam_id:
        flash("Your Steam account is already linked.", "error")
        return redirect(url_for("settings"))

    # The random part ties the answer to this session.  Without it, someone
    # could get another user to open their own answer from Steam.
    return_to = public_url(
        "steam_link_callback", state=secrets.token_urlsafe(16)
    )
    session[_SESSION_KEY] = {
        "user_id": current_user.id,
        "return_to": return_to,
    }
    return redirect(build_login_url(return_to, realm=public_url("index")))


@app.route("/settings/steam/callback")
@login_required
def steam_link_callback():
    """Link the Steam account the user has signed in to."""
    pending = session.pop(_SESSION_KEY, None)
    if not pending or pending["user_id"] != current_user.id:
        flash("Please start linking your Steam account again.", "error")
        return redirect(url_for("settings"))

    try:
        steam_id = verify_login(request.args, pending["return_to"])
    except SteamOpenIDError as exc:
        flash(f"Could not link Steam account: {exc}", "error")
        return redirect(url_for("settings"))

    claim_account(current_user, "steam_id", steam_id)
    # Steam's sign-in does not give a name, so there is a stand-in for it in
    # case the profile cannot be fetched.
    save_profile(current_user, PLATFORM_STEAM, "Steam account")
    flash("Steam account linked successfully!", "success")
    return redirect(url_for("settings"))
