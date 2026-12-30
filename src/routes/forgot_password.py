"""Route for requesting a link to reset a forgotten password."""

from __future__ import annotations

from flask import flash, redirect, render_template, request, url_for
from werkzeug.wrappers import Response

from .. import app
from ..helpers.background import run_in_background
from ..helpers.client_address import get_client_address
from ..helpers.password_reset import send_reset_links
from ..helpers.rate_limit import allow

# Requests per hour from one address.
MAX_REQUESTS_PER_ADDRESS: int = 10


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password() -> str | Response:
    """
    Ask for an email address and send a link to reset the password.

    The answer is the same whether or not an account has this address.  The
    search for it happens in the background, so that the time until the answer
    does not tell either.
    """
    if request.method != "POST":
        return render_template("forgot_password.html")

    email = request.form.get("email", "").strip()
    if not email:
        flash("Please enter your email address.", "error")
        return redirect(url_for("forgot_password"))

    address = get_client_address()
    if address and not allow(
        f"forgot-password:{address}", MAX_REQUESTS_PER_ADDRESS
    ):
        flash("Too many requests. Please try again in an hour.", "error")
        return redirect(url_for("forgot_password"))

    run_in_background(send_reset_links, email)
    flash(
        "If an account has this email address, a link to reset the password is "
        "on its way. It works for one hour. If you do not receive it, check "
        "your spam folder or try again in an hour.",
        "success",
    )
    return redirect(url_for("login"))
