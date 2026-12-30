"""Route for unlinking a PlayStation Network account."""

from flask import flash, redirect, url_for
from flask_login import current_user, login_required
from werkzeug.wrappers import Response

from .. import app
from ..helpers.account_link import unlink_account
from ..helpers.csrf import csrf_required
from ..helpers.platform import PLATFORM_PSN


@app.route("/settings/psn/unlink", methods=["POST"])
@login_required
@csrf_required("settings")
def psn_unlink() -> Response:
    """Unlink the user's PSN account and delete its synced data."""
    unlink_account(current_user, PLATFORM_PSN)
    flash("PSN account unlinked and its synced data deleted.", "success")
    return redirect(url_for("settings"))
