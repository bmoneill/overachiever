"""Logout route."""

from flask import redirect, url_for
from flask_login import current_user, login_required, logout_user

from .. import app
from ..helpers import login_sessions
from ..models import db


@app.route("/logout")
@login_required
def logout():
    """Logout the user."""
    login_sessions.revoke(current_user.get_id())
    db.session.commit()
    logout_user()
    return redirect(url_for("login"))
