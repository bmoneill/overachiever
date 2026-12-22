"""
Authlib registry for OpenID Connect providers (Google and Microsoft).

Providers are only registered when their credentials are present in the
environment, so SSO is entirely optional.

Environment variables
---------------------
GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET
MICROSOFT_CLIENT_ID / MICROSOFT_CLIENT_SECRET
STEAM_SSO_ENABLED
    Set to ``true`` to offer Steam sign-in / linking (no key needed).
MICROSOFT_TENANT
    Defaults to ``consumers`` (personal Microsoft accounts only). Note that
    the multi-tenant ``common`` and ``organizations`` authorities use a
    templated issuer that Authlib's default validation rejects.
"""

from __future__ import annotations

import os

from authlib.integrations.flask_client import OAuth

oauth = OAuth()

#: Display names, keyed by provider id.
PROVIDER_LABELS: dict[str, str] = {
    "google": "Google",
    "microsoft": "Microsoft",
    "steam": "Steam",
}

#: Providers whose email claim is trustworthy enough to skip our own
#: verification email. Microsoft does not publish a verified flag.
TRUSTED_EMAIL_PROVIDERS = frozenset({"google"})

_GOOGLE_METADATA = (
    "https://accounts.google.com/.well-known/openid-configuration"
)
_MICROSOFT_METADATA = (
    "https://login.microsoftonline.com/{tenant}/v2.0/"
    ".well-known/openid-configuration"
)


def _register_providers() -> None:
    """Register every provider that has credentials configured."""
    if os.environ.get("GOOGLE_CLIENT_ID"):
        oauth.register(
            name="google",
            client_id=os.environ["GOOGLE_CLIENT_ID"],
            client_secret=os.environ.get("GOOGLE_CLIENT_SECRET", ""),
            server_metadata_url=_GOOGLE_METADATA,
            client_kwargs={"scope": "openid email profile"},
        )
    if os.environ.get("MICROSOFT_CLIENT_ID"):
        tenant = os.environ.get("MICROSOFT_TENANT", "consumers")
        oauth.register(
            name="microsoft",
            client_id=os.environ["MICROSOFT_CLIENT_ID"],
            client_secret=os.environ.get("MICROSOFT_CLIENT_SECRET", ""),
            server_metadata_url=_MICROSOFT_METADATA.format(tenant=tenant),
            client_kwargs={"scope": "openid email profile"},
        )


def init_oauth(app) -> None:
    """Attach the registry to ``app`` and register configured providers."""
    oauth.init_app(app)
    _register_providers()


def oidc_providers() -> list[str]:
    """Return ids of the configured OIDC providers."""
    return [
        name
        for name in ("google", "microsoft")
        if name in getattr(oauth, "_registry", {})
    ]


def get_client(provider: str):
    """Return the Authlib client for ``provider`` or ``None``."""
    if provider not in oidc_providers():
        return None
    return oauth.create_client(provider)


def steam_enabled() -> bool:
    """
    Return ``True`` if Steam sign-in should be offered.

    Steam OpenID needs no key, so it is switched on explicitly with
    ``STEAM_SSO_ENABLED`` (``true`` / ``1`` / ``yes``). Off by default.
    Read at call time so tests can toggle it.
    """
    return os.environ.get("STEAM_SSO_ENABLED", "").strip().lower() in (
        "true",
        "1",
        "yes",
    )


def available_providers() -> list[str]:
    """Return the SSO provider ids that are configured and usable."""
    return [*oidc_providers(), *(["steam"] if steam_enabled() else [])]
