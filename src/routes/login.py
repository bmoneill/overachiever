"""Login route."""

from flask import flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_user
from werkzeug.security import check_password_hash

from .. import app
from ..helpers import login_sessions
from ..helpers.account_deletion import abort_if_deleted
from ..helpers.account_lookup import find_by_username
from ..helpers.password_attempts import TOO_MANY_ATTEMPTS, allow_login
from ..helpers.redirects import local_path_or
from ..models import db
from ._helpers import ALLOW_REGISTRATION


@app.route("/login", methods=["GET", "POST"])
def login():
    """
    Render the login page and handle login form submission.

    Blocks login for accounts whose email address has not yet been verified
    and offers a link to resend the verification email.
    """
    if current_user.is_authenticated:
        return redirect(url_for("my_games"))

    next_page = request.args.get("next")
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        if not username or not password:
            flash("Please fill in all fields.", "error")
            return redirect(url_for("login", next=next_page))

        if not allow_login(username):
            flash(TOO_MANY_ATTEMPTS, "error")
            return redirect(url_for("login", next=next_page))

        user = find_by_username(username)
        if user is None or not check_password_hash(
            user.password_hash, password
        ):
            flash("Invalid username or password.", "error")
            return redirect(url_for("login", next=next_page))

        if not user.email_verified:
            # Store the user in the session so the resend page can pick it up.
            session["pending_verification_user_id"] = user.id
            flash(
                "Please verify your email address before logging in. "
                "Check your inbox or request a new verification email.",
                "error",
            )
            return redirect(url_for("verify_email_sent"))

        user.login_token = login_sessions.create(user.id)
        abort_if_deleted(user.id)
        db.session.commit()
        login_user(user, remember=request.form.get("remember") == "on")
        return redirect(local_path_or(next_page, url_for("my_games")))

    return render_template(
        "login.html",
        allow_registration=ALLOW_REGISTRATION,
        next_page=next_page,
    )
