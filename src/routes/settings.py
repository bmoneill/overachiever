"""Settings route."""

from flask import flash, redirect, render_template, url_for
from flask_login import current_user, login_required

from .. import app
from ..helpers.account_link import unlink_account
from ..helpers.platform import (
    PLATFORM_ID_MAP,
    PLATFORM_PSN,
    PLATFORM_STEAM,
    PLATFORM_XBOX,
)
from ..helpers.platform_data import platforms_with_games
from ..helpers.platform_profiles import get_profile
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
        # Unlinking used to keep the games, so there can be some without an
        # account.
        platforms_with_games=[
            PLATFORM_ID_MAP[platform]
            for platform in platforms_with_games(current_user.id)
        ],
    )


@app.route("/settings/xbox/unlink", methods=["POST"])
@login_required
def xbox_unlink():
    """Unlink the user's Xbox account and delete its synced data."""
    unlink_account(current_user, PLATFORM_XBOX)
    flash("Xbox account unlinked and its synced data deleted.", "success")
    return redirect(url_for("settings"))


@app.route("/settings/steam/unlink", methods=["POST"])
@login_required
def steam_unlink():
    """Unlink the user's Steam account and delete its synced data."""
    unlink_account(current_user, PLATFORM_STEAM)
    flash("Steam account unlinked and its synced data deleted.", "success")
    return redirect(url_for("settings"))
