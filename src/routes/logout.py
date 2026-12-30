"""Logout route."""

from __future__ import annotations

from flask import redirect, url_for
from flask_login import current_user, logout_user
from werkzeug.wrappers import Response

from .. import app
from ..helpers import login_sessions
from ..helpers.csrf import csrf_required
from ..models import db


@app.route("/logout", methods=["POST"])
@csrf_required("index")
def logout() -> Response:
    """
    Logout the user.

    A login is not required.  Users whose login has ended already would
    otherwise be sent back here after logging in again.
    """
    if current_user.is_authenticated:
        login_sessions.revoke(current_user.get_id())
        db.session.commit()
        logout_user()
    return redirect(url_for("login"))
