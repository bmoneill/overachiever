"""Route for changing the password of the current user."""

from __future__ import annotations

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.wrappers import Response

from .. import app
from ..helpers import password_change
from ..helpers.csrf import csrf_required
from ..helpers.password_attempts import (
    TOO_MANY_ATTEMPTS,
    allow_password_prompt,
)
from ..helpers.passwords import PASSWORD_RULES, is_valid_password
from ..models import db


def _change(current: str, new: str) -> str | None:
    """
    Change the password and end all other logins.

    :param current: The current password as entered.
    :param new: The new password.
    :return: A message for the user if the password was not changed.
    """
    if not is_valid_password(new):
        return PASSWORD_RULES
    if not allow_password_prompt(current_user.id):
        return TOO_MANY_ATTEMPTS
    if not check_password_hash(current_user.password_hash, current):
        return "Wrong password. Your password was not changed."

    # This takes a moment, so do it before others have to wait.
    password_hash = generate_password_hash(new)
    if not password_change.is_password_current(current_user):
        db.session.rollback()
        return "Your password was just changed on another device."
    password_change.change_password(
        current_user, password_hash, keep_login=current_user.get_id()
    )
    db.session.commit()
    return None


@app.route("/settings/password", methods=["GET", "POST"])
@login_required
@csrf_required("change_password")
def change_password() -> str | Response:
    """Ask for the current and a new password, then change it."""
    if request.method != "POST":
        return render_template("change_password.html")

    error = _change(
        request.form.get("current_password", ""),
        request.form.get("password", ""),
    )
    if error:
        flash(error, "error")
        return redirect(url_for("change_password"))
    flash(
        "Your password has been changed. All other devices were logged out.",
        "success",
    )
    return redirect(url_for("settings"))
