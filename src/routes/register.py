"""Register route."""

from flask import flash, redirect, render_template, request, session, url_for
from flask_login import current_user
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash

from .. import app
from ..helpers.client_address import get_client_address
from ..helpers.email import (
    reserve_verification_email,
    send_verification_email,
)
from ..helpers.rate_limit import allow
from ..helpers.share import public_url
from ..helpers.terms import record_acceptance
from ..helpers.usernames import USERNAME_RULES, is_valid_username
from ..models import db
from ..models.email_verification_token import EmailVerificationToken
from ..models.user import User
from ._helpers import ALLOW_REGISTRATION

# Accounts that can be made per hour from one address.  The emails they cause
# are limited for all visitors together, see helpers/email.py.
MAX_REGISTRATIONS_PER_ADDRESS: int = 10


@app.route("/register", methods=["GET", "POST"])
def register():
    """
    Render the registration form and handle new account creation.

    On successful submission the user account is created in an unverified
    state, a one-time verification token is generated, a verification email
    is dispatched via MailTrap, and the user is redirected to the
    'check your inbox' holding page.
    """
    if not ALLOW_REGISTRATION:
        flash("Registration is currently disabled.", "error")
        return redirect(url_for("login"))

    if current_user.is_authenticated:
        return redirect(url_for("my_games"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")

        if not username or not email or not password:
            flash("Please fill in all fields.", "error")
            return redirect(url_for("register"))

        # The browser requires the box too, but that can be bypassed.
        if request.form.get("accept_terms") != "on":
            flash(
                "Please confirm that you are at least 18 and agree to the "
                "Terms of Service and Privacy Policy.",
                "error",
            )
            return redirect(url_for("register"))

        if not is_valid_username(username):
            flash(USERNAME_RULES, "error")
            return redirect(url_for("register"))

        address = get_client_address()
        if address and not allow(
            f"register:{address}", MAX_REGISTRATIONS_PER_ADDRESS
        ):
            flash(
                "Too many accounts were created from your network. Please try "
                "again in an hour.",
                "error",
            )
            return redirect(url_for("register"))

        existing = User.query.filter(
            db.or_(User.username == username, User.email == email)
        ).first()
        if existing:
            flash("Username or email is already taken.", "error")
            return redirect(url_for("register"))

        new_user = User(
            username=username,
            email=email,
            password_hash=generate_password_hash(password),
            email_verified=False,
        )
        record_acceptance(new_user)
        db.session.add(new_user)
        try:
            # Flush to obtain new_user.id before committing.
            db.session.flush()
        except IntegrityError:
            # Another request was faster, e.g. because of a double click.
            db.session.rollback()
            flash("Username or email is already taken.", "error")
            return redirect(url_for("register"))

        token_record = EmailVerificationToken.create_for_user(new_user.id)
        db.session.commit()

        verify_url = public_url("verify_email", token=token_record.token)

        email_sent = False
        if reserve_verification_email(email):
            try:
                send_verification_email(email, username, verify_url)
                email_sent = True
            except Exception:
                app.logger.exception("Could not send verification email")

        if not email_sent:
            # Don't block registration if the email send fails; the user can
            # request a resend from the holding page.
            flash(
                "Account created, but we couldn't send the verification "
                "email. You can request a new one below.",
                "warning",
            )

        session["pending_verification_user_id"] = new_user.id
        return redirect(url_for("verify_email_sent"))

    return render_template("register.html")
