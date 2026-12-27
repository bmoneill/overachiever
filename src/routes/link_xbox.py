"""
Routes for linking an Xbox account.

Users prove that they own the account by putting a one-time code in its bio.
"""

from __future__ import annotations

import secrets

from flask import flash, redirect, request, session, url_for
from flask_login import current_user, login_required

from .. import app
from ..api.profile import ProfileAPIError
from ..api.xbox import XboxProfileAPI
from ..helpers.account_link import claim_account
from ..helpers.platform import PLATFORM_XBOX
from ..helpers.platform_profiles import save_profile

_SESSION_KEY = "xbox_link"


def get_pending_xbox_link() -> dict | None:
    """
    Return the Xbox account the current user is in the process of linking.

    :return: A dict with ``xuid``, ``gamertag`` and ``code``, or ``None``.
    """
    pending = session.get(_SESSION_KEY)
    if pending and pending["user_id"] == current_user.id:
        return pending
    return None


@app.route("/settings/xbox/link", methods=["POST"])
@login_required
def xbox_link():
    """Look up a gamertag and give the user a code to put in its bio."""
    gamertag = request.form.get("gamertag", "").strip()
    if not gamertag:
        flash("Please enter a valid gamertag.", "error")
        return redirect(url_for("settings"))

    if current_user.xuid:
        flash("Your Xbox account is already linked.", "error")
        return redirect(url_for("settings"))

    try:
        xuid = XboxProfileAPI.get_xuid_from_gamertag(gamertag)
    except ProfileAPIError as exc:
        flash(f"Could not link Xbox account: {exc}", "error")
        return redirect(url_for("settings"))

    session[_SESSION_KEY] = {
        "user_id": current_user.id,
        "xuid": xuid,
        "gamertag": gamertag,
        "code": f"OA-{secrets.token_hex(4).upper()}",
    }
    return redirect(url_for("settings"))


@app.route("/settings/xbox/verify", methods=["POST"])
@login_required
def xbox_link_verify():
    """Link the pending Xbox account if its bio contains the code."""
    pending = get_pending_xbox_link()
    if not pending:
        flash("Please start linking your Xbox account again.", "error")
        return redirect(url_for("settings"))

    try:
        bio = XboxProfileAPI().get_bio(pending["gamertag"], pending["xuid"])
    except ProfileAPIError as exc:
        flash(f"Could not verify Xbox account: {exc}", "error")
        return redirect(url_for("settings"))

    if pending["code"] not in bio.upper():
        flash(
            "Your Xbox bio does not contain the code yet. Changes can take a "
            "few minutes to become visible.",
            "error",
        )
        return redirect(url_for("settings"))

    claim_account(current_user, "xuid", pending["xuid"])
    save_profile(current_user, PLATFORM_XBOX, pending["gamertag"])
    session.pop(_SESSION_KEY)
    flash("Xbox account linked successfully!", "success")
    return redirect(url_for("settings"))
