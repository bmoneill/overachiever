"""Route for deleting the account of the current user."""

from __future__ import annotations

from flask import flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, logout_user
from werkzeug.security import check_password_hash
from werkzeug.wrappers import Response

from .. import app
from ..helpers import account_deletion
from ..helpers.avatar_files import remove_unused
from ..helpers.csrf import csrf_required
from ..helpers.password_attempts import (
    TOO_MANY_ATTEMPTS,
    allow_password_prompt,
)
from ..models import db


@app.route("/settings/delete-account", methods=["GET", "POST"])
@login_required
@csrf_required("delete_account")
def delete_account() -> str | Response:
    """
    Ask the user whether they are sure, then delete their account.

    The password is required because browsers can stay logged in for weeks, so
    whoever is using this one may not be the owner of the account.
    """
    if request.method != "POST":
        return render_template("delete_account.html")

    if not allow_password_prompt(current_user.id):
        flash(TOO_MANY_ATTEMPTS, "error")
        return redirect(url_for("delete_account"))

    password = request.form.get("password", "")
    if not check_password_hash(current_user.password_hash, password):
        flash("Wrong password. Your account was not deleted.", "error")
        return redirect(url_for("delete_account"))

    avatar_urls = account_deletion.delete_account(current_user.id)
    db.session.commit()
    remove_unused(avatar_urls)
    # Forget steps in progress, such as linking an account.  This must come
    # first: logging out leaves a note here to remove the "Remember me" cookie.
    session.clear()
    logout_user()
    flash("Your account has been deleted.", "success")
    return redirect(url_for("login"))
