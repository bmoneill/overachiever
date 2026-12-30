"""
Routes for email verification.

Handles three concerns:
- Consuming a verification token from a link in an email.
- Showing the "check your inbox" holding page after registration.
- Resending a verification email for users whose token has expired.
"""

from __future__ import annotations

from flask import flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash
from werkzeug.wrappers import Response

from .. import app
from ..helpers.account_deletion import abort_if_deleted
from ..helpers.email import (
    reserve_verification_email,
    send_verification_email,
)
from ..helpers.login import log_in
from ..helpers.password_attempts import (
    TOO_MANY_ATTEMPTS,
    allow_password_prompt,
)
from ..helpers.share import public_url
from ..models import db
from ..models.email_verification_token import EmailVerificationToken
from ..models.user import User


def _verify(user: User, password: str) -> str | None:
    """
    Mark the address of a user as verified and log them in.

    :param user: The user the link was sent to.
    :param password: The password as entered.
    :return: A message for the user if this did not work.
    """
    if not allow_password_prompt(user.id):
        return TOO_MANY_ATTEMPTS
    if check_password_hash(user.password_hash, password):
        user.email_verified = True
        EmailVerificationToken.query.filter_by(user_id=user.id).delete()
        if log_in(user):
            session.pop("pending_verification_user_id", None)
            return None
    return "Wrong password. Your email address was not verified."


@app.route("/verify-email/<string:token>", methods=["GET", "POST"])
def verify_email(token: str) -> str | Response:
    """
    Verify a user's email address using the token from their verification email.

    Looks up the token, checks it has not expired, and asks for the password of
    the account.  Anyone can sign up with the address of somebody else, who must
    not activate that account by just opening the link.  With the password, the
    user's email is marked as verified, the token is deleted and the user is
    logged in.

    :param token: The URL-safe verification token from the email link.
    """
    record: EmailVerificationToken | None = (
        EmailVerificationToken.query.filter_by(token=token).first()
    )

    if record is None or record.is_expired:
        if record is not None:
            db.session.delete(record)
            db.session.commit()
        flash(
            "This verification link is invalid or has expired. "
            "Please request a new one.",
            "error",
        )
        return redirect(url_for("login"))

    user: User | None = db.session.get(User, record.user_id)
    if user is None:
        db.session.delete(record)
        db.session.commit()
        flash("User not found.", "error")
        return redirect(url_for("login"))

    if request.method != "POST":
        return render_template("verify_email.html", token=token, user=user)

    error = _verify(user, request.form.get("password", ""))
    if error:
        flash(error, "error")
        return redirect(url_for("verify_email", token=token))
    flash("Your email has been verified!", "success")
    return redirect(url_for("my_games"))


@app.route("/verify-email-sent")
def verify_email_sent():
    """
    Render the 'check your inbox' page shown after registration.

    The pending user's email address is fetched from the session so it can
    be displayed in the template.  If no pending user is found the visitor is
    redirected to the login page.
    """
    user_id: int | None = session.get("pending_verification_user_id")
    if not user_id:
        return redirect(url_for("login"))

    user: User | None = db.session.get(User, user_id)
    if user is None or user.email_verified:
        session.pop("pending_verification_user_id", None)
        return redirect(url_for("login"))

    return render_template("verify_email_sent.html", email=user.email)


@app.route("/resend-verification", methods=["POST"])
def resend_verification():
    """
    Resend a verification email to the user stored in the session.

    Generates a fresh token (revoking any existing one), sends the email,
    and redirects back to the 'check your inbox' page.
    """
    user_id: int | None = session.get("pending_verification_user_id")
    if not user_id:
        flash(
            "No pending verification found. Please register or log in.",
            "error",
        )
        return redirect(url_for("login"))

    user: User | None = db.session.get(User, user_id)
    if user is None or user.email_verified:
        session.pop("pending_verification_user_id", None)
        return redirect(url_for("login"))

    # Checked first, because a new token makes the previous email useless.
    if not reserve_verification_email(user.email):
        flash(
            "Too many verification emails were requested. Please use the "
            "latest one, or try again in an hour.",
            "error",
        )
        return redirect(url_for("verify_email_sent"))

    abort_if_deleted(user.id)
    token_record = EmailVerificationToken.create_for_user(user.id)
    db.session.commit()

    verify_url = public_url("verify_email", token=token_record.token)

    try:
        send_verification_email(user.email, user.username, verify_url)
        flash(
            "A new verification email has been sent. Please check your inbox.",
            "success",
        )
    except Exception:
        app.logger.exception("Could not send verification email")
        flash(
            "Failed to send verification email. Please try again later.",
            "error",
        )

    return redirect(url_for("verify_email_sent"))
