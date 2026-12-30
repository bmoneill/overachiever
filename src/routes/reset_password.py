"""Route for choosing a new password with a link from an email."""

from __future__ import annotations

from flask import flash, redirect, render_template, request, session, url_for
from werkzeug.security import generate_password_hash
from werkzeug.wrappers import Response

from .. import app
from ..helpers import account_tokens
from ..helpers.account_deletion import abort_if_deleted
from ..helpers.password_change import change_password
from ..helpers.passwords import PASSWORD_RULES, is_valid_password
from ..helpers.terms import record_acceptance
from ..models import db
from ..models.account_token import AccountToken
from ..models.email_verification_token import EmailVerificationToken
from ..models.user import User


def _reject_link() -> Response:
    """Tell the user that the link does not work and offer a new one."""
    flash(
        "This link is invalid or has expired. Please request a new one.",
        "error",
    )
    return redirect(url_for("forgot_password"))


def _save(record: AccountToken, user: User, password: str) -> bool:
    """
    Save the new password and use up the link.

    The link proves that the user owns the email address, so an account that
    was not verified yet is verified by this.

    :return: ``False`` if the link was used or revoked meanwhile.
    """
    # This takes a moment, so do it before others have to wait.
    password_hash = generate_password_hash(password)
    abort_if_deleted(user.id)
    if not account_tokens.consume(record):
        db.session.rollback()
        return False
    change_password(user, password_hash)
    if not user.email_verified:
        user.email_verified = True
        record_acceptance(user)
        EmailVerificationToken.query.filter_by(user_id=user.id).delete()
    db.session.commit()
    return True


@app.route("/reset-password/<string:token>", methods=["GET", "POST"])
def reset_password(token: str) -> str | Response:
    """
    Show the form for a new password, and save it.

    Opening the page changes nothing, since some mail providers open links to
    check them.  An unverified account may have been made by somebody else, so
    its new owner has to agree to the Terms.

    :param token: The token from the link.
    """
    record = account_tokens.find(token, account_tokens.PASSWORD_RESET)
    user = db.session.get(User, record.user_id) if record else None
    if record is None or user is None:
        return _reject_link()

    if request.method != "POST":
        return render_template("reset_password.html", token=token, user=user)

    password = request.form.get("password", "")
    error = None
    if not is_valid_password(password):
        error = PASSWORD_RULES
    elif not user.email_verified and request.form.get("accept_terms") != "on":
        error = (
            "Please confirm that you are at least 18 and agree to the Terms of "
            "Service and Privacy Policy."
        )
    if error:
        flash(error, "error")
        return redirect(url_for("reset_password", token=token))

    if not _save(record, user, password):
        return _reject_link()
    session.pop("pending_verification_user_id", None)
    flash(
        "Your password has been changed and all devices were logged out. You "
        "can now log in.",
        "success",
    )
    return redirect(url_for("login"))
