"""
Routes for linking a PlayStation Network account.

Users prove that they own the account by putting a one-time code in the "About
Me" text of its profile.
"""

from __future__ import annotations

import secrets

from flask import flash, redirect, request, session, url_for
from flask_login import current_user, login_required
from werkzeug.wrappers import Response

from .. import app
from ..api.profile import ProfileAPIError
from ..api.psn import PSNProfileAPI
from ..helpers.account_link import claim_account
from ..helpers.csrf import csrf_required
from ..helpers.platform import PLATFORM_PSN
from ..helpers.platform_profiles import save_profile

_SESSION_KEY = "psn_link"


def get_pending_psn_link() -> dict | None:
    """
    Return the PSN account the current user is in the process of linking.

    :return: A dict with ``account_id``, ``online_id`` and ``code``, or
        ``None``.
    """
    pending = session.get(_SESSION_KEY)
    if pending and pending["user_id"] == current_user.id:
        return pending
    return None


@app.route("/settings/psn/link", methods=["POST"])
@login_required
@csrf_required("settings")
def psn_link() -> Response:
    """Look up an online ID and give the user a code to put in its profile."""
    online_id = request.form.get("online_id", "").strip()
    if not online_id:
        flash("Please enter a PSN online ID.", "error")
        return redirect(url_for("settings"))

    if current_user.psn_id:
        flash("Your PSN account is already linked.", "error")
        return redirect(url_for("settings"))

    try:
        account_id = PSNProfileAPI().resolve_online_id(online_id)
    except ProfileAPIError as exc:
        flash(f"Could not link PSN account: {exc}", "error")
        return redirect(url_for("settings"))

    session[_SESSION_KEY] = {
        "user_id": current_user.id,
        "account_id": account_id,
        "online_id": online_id,
        "code": f"OA-{secrets.token_hex(4).upper()}",
    }
    return redirect(url_for("settings"))


@app.route("/settings/psn/verify", methods=["POST"])
@login_required
@csrf_required("settings")
def psn_link_verify() -> Response:
    """Link the pending PSN account if its profile contains the code."""
    pending = get_pending_psn_link()
    if not pending:
        flash("Please start linking your PSN account again.", "error")
        return redirect(url_for("settings"))

    try:
        # Looked up by the permanent ID, since online IDs can change hands.
        about_me = PSNProfileAPI().get_about_me(pending["account_id"])
    except ProfileAPIError as exc:
        flash(f"Could not verify PSN account: {exc}", "error")
        return redirect(url_for("settings"))

    if pending["code"] not in about_me.upper():
        flash(
            'Your "About Me" text does not contain the code yet. Changes can '
            "take a few minutes to become visible. If the code is there, check "
            "that your PlayStation privacy settings let anyone see your "
            "profile.",
            "error",
        )
        return redirect(url_for("settings"))

    claim_account(current_user, "psn_id", pending["account_id"])
    save_profile(current_user, PLATFORM_PSN, pending["online_id"])
    session.pop(_SESSION_KEY)
    flash("PSN account linked successfully!", "success")
    return redirect(url_for("settings"))
