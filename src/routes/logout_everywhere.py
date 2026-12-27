"""Route for ending every login of the current user."""

from __future__ import annotations

from flask import flash, redirect, url_for
from flask_login import current_user, login_required, logout_user
from werkzeug.wrappers import Response

from .. import app
from ..helpers import login_sessions
from ..helpers.csrf import csrf_required
from ..models import db


@app.route("/logout-everywhere", methods=["POST"])
@login_required
@csrf_required("settings")
def logout_everywhere() -> Response:
    """Log the user out on all devices, including this one."""
    login_sessions.revoke_all(current_user.id)
    db.session.commit()
    logout_user()
    flash("You have been logged out on all devices.", "success")
    return redirect(url_for("login"))
