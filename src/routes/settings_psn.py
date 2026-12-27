"""Route for unlinking a PlayStation Network account."""

from flask import flash, redirect, url_for
from flask_login import current_user, login_required
from werkzeug.wrappers import Response

from .. import app
from ..helpers.avatar_files import remove_unused
from ..helpers.csrf import csrf_required
from ..helpers.platform import PLATFORM_PSN
from ..helpers.platform_profiles import delete_profile
from ..models import db


@app.route("/settings/psn/unlink", methods=["POST"])
@login_required
@csrf_required("settings")
def psn_unlink() -> Response:
    """Unlink the user's PSN account (set psn_id to NULL)."""
    current_user.psn_id = None
    avatar_url = delete_profile(current_user, PLATFORM_PSN)
    db.session.commit()
    remove_unused([avatar_url])
    flash("PSN account unlinked.", "success")
    return redirect(url_for("settings"))
