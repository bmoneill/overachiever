"""Routes for changing the email address of the current user."""

from __future__ import annotations

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash
from werkzeug.wrappers import Response

from .. import app
from ..helpers import account_tokens
from ..helpers.account_deletion import abort_if_deleted
from ..helpers.account_emails import (
    send_email_change_email,
    send_email_changed_notice,
)
from ..helpers.account_lookup import is_taken
from ..helpers.background import run_in_background
from ..helpers.csrf import csrf_required
from ..helpers.email import reserve_email
from ..helpers.email_address import EMAIL_RULES, normalize_email
from ..helpers.password_attempts import (
    TOO_MANY_ATTEMPTS,
    allow_password_prompt,
)
from ..helpers.rate_limit import allow
from ..helpers.share import public_url
from ..helpers.unverified_accounts import release_expired
from ..models import db
from ..models.account_token import AccountToken

# Requests per hour by one user, who could otherwise use up the emails that may
# be sent to everybody.
MAX_REQUESTS_PER_USER: int = 5


def _request_change(email: str | None, password: str) -> str | None:
    """
    Send a link to the new address.

    Whether another account uses the address is only checked once the link is
    opened, so that only the owner of the address learns about it.

    :param email: The new address, or ``None`` if it is not valid.
    :param password: The current password as entered.
    :return: A message for the user if no link was sent.
    """
    if email is None:
        return EMAIL_RULES
    if email == current_user.email:
        return "This is your email address already."
    if not allow_password_prompt(current_user.id):
        return TOO_MANY_ATTEMPTS
    if not check_password_hash(current_user.password_hash, password):
        return "Wrong password. Your email address was not changed."
    if not (
        allow(f"change-email:{current_user.id}", MAX_REQUESTS_PER_USER)
        and reserve_email(email)
    ):
        return "Too many emails were requested. Please try again in an hour."

    abort_if_deleted(current_user.id)
    token = account_tokens.create(
        current_user.id, account_tokens.EMAIL_CHANGE, email
    )
    db.session.commit()
    try:
        send_email_change_email(
            email,
            current_user.username,
            public_url("confirm_email", token=token),
        )
    except Exception:
        app.logger.exception("Could not send email change email")
        return "Failed to send the email. Please try again later."
    return None


@app.route("/settings/email", methods=["GET", "POST"])
@login_required
@csrf_required("change_email")
def change_email() -> str | Response:
    """Ask for a new address and the password, then send a link to it."""
    if request.method != "POST":
        return render_template("change_email.html")

    email = normalize_email(request.form.get("email", ""))
    error = _request_change(email, request.form.get("password", ""))
    if error:
        flash(error, "error")
        return redirect(url_for("change_email"))
    flash(
        f"We've sent a link to {email}. Open it within an hour to finish the "
        "change.",
        "success",
    )
    return redirect(url_for("settings"))


def _save(record: AccountToken) -> str | None:
    """
    Change the address to the one that the link was sent to.

    :param record: The record of the token in the link.
    :return: A message for the user if the address was not changed.
    """
    email = record.email
    abort_if_deleted(current_user.id)
    if not account_tokens.consume(record):
        db.session.rollback()
        return "This link has been used already."
    release_expired(email=email)
    taken = is_taken(email=email, except_id=current_user.id)
    if not taken:
        current_user.email = email
        # Links that were sent to the previous address must stop working.
        account_tokens.revoke_all(current_user.id)
        try:
            db.session.commit()
        except IntegrityError:
            taken = True
    if taken:
        db.session.rollback()
        return "Another account uses this email address."
    return None


def _notify_previous_address(email: str, username: str) -> None:
    """Tell the owner of the previous address, who may not know about this."""
    if reserve_email(email):
        send_email_changed_notice(email, username)


@app.route("/settings/email/<string:token>", methods=["GET", "POST"])
@login_required
@csrf_required("settings")
def confirm_email(token: str) -> str | Response:
    """
    Ask for confirmation of a new address, then change it.

    The user has to be logged in, because the link may have been sent to a
    stranger, whose address would otherwise end up on the account.

    :param token: The token from the link.
    """
    record = account_tokens.find(token, account_tokens.EMAIL_CHANGE)
    if record is None or record.user_id != current_user.id:
        flash(
            "This link is invalid or has expired, or belongs to another "
            "account.",
            "error",
        )
        return redirect(url_for("settings"))
    if request.method != "POST":
        return render_template(
            "confirm_email.html", token=token, email=record.email
        )

    previous = current_user.email
    error = _save(record)
    if error:
        flash(error, "error")
        return redirect(url_for("settings"))
    run_in_background(_notify_previous_address, previous, current_user.username)
    flash("Your email address has been changed.", "success")
    return redirect(url_for("settings"))
