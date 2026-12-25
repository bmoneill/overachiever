"""Settings route."""

from flask import flash, redirect, render_template, url_for
from flask_login import current_user, login_required

from .. import app
from ..api.profile import ProfileAPIError
from ..api.psn import PSNProfileAPI
from ..api.steam import SteamProfileAPI
from ..api.xbox import XboxProfileAPI
from ..models import db
from .link_psn import get_pending_psn_link
from .link_xbox import get_pending_xbox_link


@app.route("/settings")
@login_required
def settings():
    """User settings page with linked platform accounts."""
    xbox_profile = None
    if current_user.xuid:
        try:
            api = XboxProfileAPI()
            xbox_profile = api.get_user_profile(current_user.xuid)
        except ProfileAPIError:
            print("Some error occurred while fetching the Xbox profile.")
            pass

    steam_profile = None
    if current_user.steam_id:
        try:
            api = SteamProfileAPI()
            steam_profile = api.get_user_profile(current_user.steam_id)
        except ProfileAPIError:
            pass

    psn_profile = None
    if current_user.psn_id:
        try:
            psn_profile = PSNProfileAPI().get_user_profile(current_user.psn_id)
        except ProfileAPIError:
            pass

    return render_template(
        "settings.html",
        xbox_profile=xbox_profile,
        steam_profile=steam_profile,
        psn_profile=psn_profile,
        psn_pending=get_pending_psn_link(),
        xbox_pending=get_pending_xbox_link(),
    )


@app.route("/settings/xbox/unlink", methods=["POST"])
@login_required
def xbox_unlink():
    """Unlink the user's Xbox account (set XUID to NULL)."""
    current_user.xuid = None
    db.session.commit()
    flash("Xbox account unlinked.", "success")
    return redirect(url_for("settings"))


@app.route("/settings/steam/unlink", methods=["POST"])
@login_required
def steam_unlink():
    """Unlink the user's Steam account (set steam_id to NULL)."""
    current_user.steam_id = None
    db.session.commit()
    flash("Steam account unlinked.", "success")
    return redirect(url_for("settings"))
