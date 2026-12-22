"""Google and Microsoft (OpenID Connect) sign-in and linking routes."""

from authlib.integrations.base_client.errors import OAuthError
from flask import abort, flash, redirect, request, session, url_for
from flask_login import current_user, login_required

from .. import app
from ..helpers.oauth import get_client
from ..helpers.sso import MODE_KEY, handle_identity, unlink_identity
from ..models import db


@app.route("/auth/<provider>/login")
def sso_login(provider: str):
    """
    Start the OIDC flow for ``provider``.

    ``?mode=link`` links the provider to the logged-in user.
    """
    client = get_client(provider)
    if client is None:
        abort(404)

    mode = "link" if request.args.get("mode") == "link" else "login"
    if mode == "link" and not current_user.is_authenticated:
        return redirect(url_for("login"))
    if mode == "login" and current_user.is_authenticated:
        return redirect(url_for("my_games"))

    session[MODE_KEY] = mode
    redirect_uri = url_for("sso_callback", provider=provider, _external=True)
    return client.authorize_redirect(redirect_uri)


@app.route("/auth/<provider>/callback")
def sso_callback(provider: str):
    """Complete the OIDC flow and hand the identity to the shared handler."""
    client = get_client(provider)
    if client is None:
        abort(404)

    try:
        token = client.authorize_access_token()
    except OAuthError:
        session.pop(MODE_KEY, None)
        flash("Sign-in failed. Please try again.", "error")
        return redirect(url_for("login"))

    info = token.get("userinfo") or {}
    subject = info.get("sub")
    if not subject:
        session.pop(MODE_KEY, None)
        flash("Sign-in failed. Please try again.", "error")
        return redirect(url_for("login"))

    return handle_identity(
        provider,
        str(subject),
        email=info.get("email"),
        email_verified=info.get("email_verified") is True,
    )


@app.route("/settings/sso/<provider>/unlink", methods=["POST"])
@login_required
def sso_unlink(provider: str):
    """Unlink a Google or Microsoft account from the current user."""
    if provider not in ("google", "microsoft"):
        abort(404)
    error = unlink_identity(current_user, provider)
    if error:
        flash(error, "error")
    else:
        db.session.commit()
        flash("Account unlinked.", "success")
    return redirect(url_for("settings"))
