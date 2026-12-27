"""Settings route."""

from flask import flash, redirect, render_template, url_for
from flask_login import current_user, login_required

from .. import app
from ..helpers.avatar_files import remove_unused
from ..helpers.platform import PLATFORM_PSN, PLATFORM_STEAM, PLATFORM_XBOX
from ..helpers.platform_profiles import delete_profile, get_profile
from ..models import db
from .link_psn import get_pending_psn_link
from .link_xbox import get_pending_xbox_link


@app.route("/settings")
@login_required
def settings():
    """User settings page with linked platform accounts."""
    xbox_profile = get_profile(current_user, PLATFORM_XBOX)
    steam_profile = get_profile(current_user, PLATFORM_STEAM)
    psn_profile = get_profile(current_user, PLATFORM_PSN)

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
    avatar_url = delete_profile(current_user, PLATFORM_XBOX)
    db.session.commit()
    remove_unused([avatar_url])
    flash("Xbox account unlinked.", "success")
    return redirect(url_for("settings"))


@app.route("/settings/steam/unlink", methods=["POST"])
@login_required
def steam_unlink():
    """Unlink the user's Steam account (set steam_id to NULL)."""
    current_user.steam_id = None
    avatar_url = delete_profile(current_user, PLATFORM_STEAM)
    db.session.commit()
    remove_unused([avatar_url])
    flash("Steam account unlinked.", "success")
    return redirect(url_for("settings"))
