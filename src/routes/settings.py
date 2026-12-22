"""Settings route."""

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from .. import app
from ..api.profile import ProfileAPIError
from ..api.steam import SteamProfileAPI
from ..api.xbox import XboxProfileAPI
from ..helpers.oauth import oidc_providers, steam_enabled
from ..helpers.sso import unlink_identity
from ..models import db
from ..models.oauth_identity import OAuthIdentity
from ..models.user import User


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

    linked = {
        i.provider
        for i in OAuthIdentity.query.filter_by(user_id=current_user.id)
    }
    return render_template(
        "settings.html",
        xbox_profile=xbox_profile,
        steam_profile=steam_profile,
        sso_providers=oidc_providers(),
        steam_enabled=steam_enabled(),
        sso_linked=linked,
    )


@app.route("/settings/xbox/link", methods=["POST"])
@login_required
def xbox_link():
    """Link an Xbox account by manually entering a XUID."""
    gamertag = request.form.get("gamertag", "").strip()
    if not gamertag:
        flash("Please enter a valid gamertag.", "error")
        return redirect(url_for("settings"))

    if current_user.xuid:
        flash("Your Xbox account is already linked.", "error")
        return redirect(url_for("settings"))

    xuid = XboxProfileAPI.get_xuid_from_gamertag(gamertag)

    if not xuid:
        flash("Invalid gamertag.", "error")
        return redirect(url_for("settings"))

    existing = User.query.filter(
        User.xuid == xuid, User.id != current_user.id
    ).first()
    if existing:
        flash("This Xbox account is already linked to another user.", "error")
        return redirect(url_for("settings"))

    current_user.xuid = xuid
    db.session.commit()

    flash("Xbox account linked successfully!", "success")
    return redirect(url_for("settings"))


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
    """Unlink the user's Steam account."""
    error = unlink_identity(current_user, "steam")
    if error == "No Steam account is linked.":
        # Legacy, manually-entered link with no verified identity.
        current_user.steam_id = None
        error = None
    if error:
        flash(error, "error")
    else:
        db.session.commit()
        flash("Steam account unlinked.", "success")
    return redirect(url_for("settings"))
