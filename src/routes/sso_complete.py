"""Signup completion for users arriving through SSO."""

from flask import flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_user
from sqlalchemy.exc import IntegrityError

from .. import app
from ..helpers.email import send_verification_email
from ..helpers.sso import PENDING_KEY, link_identity
from ..models import db
from ..models.email_verification_token import EmailVerificationToken
from ..models.user import UNUSABLE_PASSWORD_HASH, User
from ._helpers import ALLOW_REGISTRATION


@app.route("/auth/complete", methods=["GET", "POST"])
def sso_complete():
    """
    Ask a new SSO user for a username (and email if the provider has none).

    The email is trusted only when the provider vouched for it (Google);
    otherwise a verification email is sent, as with normal registration.
    No password is set, the account signs in through its provider.
    """
    pending = session.get(PENDING_KEY)
    if not pending or current_user.is_authenticated:
        return redirect(url_for("login"))
    if not ALLOW_REGISTRATION:
        session.pop(PENDING_KEY, None)
        flash("Registration is currently disabled.", "error")
        return redirect(url_for("login"))

    verified = bool(pending["email_verified"])

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = (
            pending["email"]
            if verified
            else request.form.get("email", "").strip()
        )
        if not username or not email:
            flash("Please fill in all fields.", "error")
            return redirect(url_for("sso_complete"))

        taken = User.query.filter(
            db.or_(User.username == username, User.email == email)
        ).first()
        if taken:
            flash("Username or email is already taken.", "error")
            return redirect(url_for("sso_complete"))

        user = User(
            username=username,
            email=email,
            password_hash=UNUSABLE_PASSWORD_HASH,
            email_verified=verified,
        )
        db.session.add(user)
        try:
            db.session.flush()
            link_identity(
                user,
                pending["provider"],
                pending["subject"],
                pending["email"] or None,
            )
            token = (
                None
                if verified
                else EmailVerificationToken.create_for_user(user.id)
            )
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("Username or email is already taken.", "error")
            return redirect(url_for("sso_complete"))

        session.pop(PENDING_KEY, None)
        if verified:
            login_user(user)
            return redirect(url_for("my_games"))

        verify_url = url_for("verify_email", token=token.token, _external=True)
        try:
            send_verification_email(email, username, verify_url)
        except Exception:
            flash(
                "Account created, but we couldn't send the verification "
                "email. You can request a new one below.",
                "warning",
            )
        session["pending_verification_user_id"] = user.id
        return redirect(url_for("verify_email_sent"))

    return render_template(
        "sso_complete.html",
        email=pending["email"],
        email_verified=verified,
    )
