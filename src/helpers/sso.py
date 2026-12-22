"""
Shared single sign-on logic used by the Steam, Google and Microsoft routes.

All providers funnel into :func:`handle_identity`, which decides whether to
link the identity to the current user, sign an existing user in, or start the
signup completion flow.
"""

from __future__ import annotations

from flask import flash, redirect, session, url_for
from flask_login import current_user, login_user
from werkzeug.wrappers import Response

from ..models import db
from ..models.oauth_identity import OAuthIdentity
from ..models.user import User
from .oauth import PROVIDER_LABELS, TRUSTED_EMAIL_PROVIDERS

MODE_KEY = "sso_mode"
PENDING_KEY = "sso_pending"


def _label(provider: str) -> str:
    """Return the display name for ``provider``."""
    return PROVIDER_LABELS.get(provider, provider.title())


def link_identity(
    user: User, provider: str, subject: str, email: str | None
) -> str | None:
    """
    Link ``(provider, subject)`` to ``user``.

    :return: An error message, or ``None`` on success. The caller commits.
    """
    existing = OAuthIdentity.find(provider, subject)
    if existing is not None:
        if existing.user_id == user.id:
            return None
        return f"This {_label(provider)} account is linked to another user."

    mine = OAuthIdentity.query.filter_by(
        user_id=user.id, provider=provider
    ).first()
    if mine is not None:
        return (
            f"A different {_label(provider)} account is already linked. "
            "Unlink it first."
        )

    if provider == "steam":
        # A matching steam_id without a verified identity is a legacy,
        # unverified claim. Proven ownership takes priority over it.
        legacy = User.query.filter(
            User.steam_id == subject, User.id != user.id
        ).first()
        if legacy is not None:
            legacy.steam_id = None
        user.steam_id = subject

    db.session.add(
        OAuthIdentity(
            user_id=user.id, provider=provider, subject=subject, email=email
        )
    )
    return None


def unlink_identity(user: User, provider: str) -> str | None:
    """
    Remove the user's ``provider`` identity.

    Refuses if it would leave the account with no way to log in.

    :return: An error message, or ``None`` on success. The caller commits.
    """
    identity = OAuthIdentity.query.filter_by(
        user_id=user.id, provider=provider
    ).first()
    if identity is None:
        return f"No {_label(provider)} account is linked."
    remaining = OAuthIdentity.query.filter(
        OAuthIdentity.user_id == user.id, OAuthIdentity.id != identity.id
    ).count()
    if not user.has_usable_password and remaining == 0:
        return (
            "You can't unlink your only login method. "
            "Link another account first."
        )
    db.session.delete(identity)
    if provider == "steam":
        user.steam_id = None
    return None


def sign_in(user: User) -> Response:
    """Log ``user`` in, or divert to email verification if still pending."""
    if not user.email_verified:
        session["pending_verification_user_id"] = user.id
        flash(
            "Please verify your email address before logging in. "
            "Check your inbox or request a new verification email.",
            "error",
        )
        return redirect(url_for("verify_email_sent"))
    login_user(user)
    return redirect(url_for("my_games"))


def handle_identity(
    provider: str,
    subject: str,
    email: str | None = None,
    email_verified: bool = False,
) -> Response:
    """
    Act on a successfully authenticated external identity.

    Reads (and clears) the mode stored when the flow started. In ``link``
    mode it attaches the identity to the logged-in user. Otherwise it signs
    in the matching user, or starts signup completion for new identities.
    Accounts are never merged automatically by email address.
    """
    # Imported here: routes are loaded after this module.
    from ..routes._helpers import ALLOW_REGISTRATION

    mode = session.pop(MODE_KEY, "login")

    if mode == "link":
        if not current_user.is_authenticated:
            return redirect(url_for("login"))
        error = link_identity(current_user, provider, subject, email)
        if error:
            flash(error, "error")
        else:
            db.session.commit()
            flash(f"{_label(provider)} account linked.", "success")
        return redirect(url_for("settings"))

    if current_user.is_authenticated:
        return redirect(url_for("my_games"))

    identity = OAuthIdentity.find(provider, subject)
    if identity is not None:
        return sign_in(identity.user)

    trusted = email_verified and provider in TRUSTED_EMAIL_PROVIDERS
    if trusted and email and User.query.filter_by(email=email).first():
        flash(
            "An account with this email already exists. Log in, then link "
            f"{_label(provider)} from your settings.",
            "error",
        )
        return redirect(url_for("login"))

    if not ALLOW_REGISTRATION:
        flash("Registration is currently disabled.", "error")
        return redirect(url_for("login"))

    session[PENDING_KEY] = {
        "provider": provider,
        "subject": subject,
        "email": email or "",
        "email_verified": trusted,
    }
    return redirect(url_for("sso_complete"))
