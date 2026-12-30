"""
Headers that tell browsers what the pages of this site may do.

They limit the damage if someone manages to add their own markup to a page, and
keep other websites from showing this one in a frame.
"""

from __future__ import annotations

import os

from flask import Flask, Response

# What pages may load and where their forms may lead.  Everything that is not
# listed has to come from this site.  Scripts and styles inside of pages are
# blocked, so they belong into files under static/.
CONTENT_SECURITY_POLICY: dict[str, tuple[str, ...]] = {
    "default-src": ("'self'",),
    # The arrow of select boxes is a data: image in components.css.
    "img-src": ("'self'", "data:"),
    "style-src": ("'self'", "https://fonts.googleapis.com"),
    "font-src": ("https://fonts.gstatic.com",),
    # Linking a Steam account is a form that redirects to Steam.  Browsers check
    # every redirect, and Steam may renew its own login on the second host.
    "form-action": (
        "'self'",
        "https://steamcommunity.com",
        "https://login.steampowered.com",
    ),
    "frame-ancestors": ("'none'",),
    "base-uri": ("'none'",),
    "object-src": ("'none'",),
}

# How long browsers remember to only use HTTPS, in seconds.
HSTS_MAX_AGE: int = 180 * 24 * 60 * 60  # 180 days


def get_headers() -> dict[str, str]:
    """
    Return the headers that all responses get.

    ``Strict-Transport-Security`` is left out unless ``PUBLIC_BASE_URL`` says
    that the site uses HTTPS, since sites without it would become unreachable.
    The request does not tell, because a proxy in front of us handles HTTPS.
    """
    headers = {
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "strict-origin-when-cross-origin",
    }
    base_url = os.environ.get("PUBLIC_BASE_URL", "").strip().lower()
    if base_url.startswith("https://"):
        headers["Strict-Transport-Security"] = f"max-age={HSTS_MAX_AGE}"
    return headers


def get_policy() -> str:
    """Return the value of the ``Content-Security-Policy`` header."""
    return "; ".join(
        " ".join((directive, *sources))
        for directive, sources in CONTENT_SECURITY_POLICY.items()
    )


def init_app(app: Flask) -> None:
    """
    Add the headers to every response of ``app``, including errors.

    :param app: The application to configure.
    """
    headers = get_headers()
    policy = get_policy()

    def add_headers(response: Response) -> Response:
        """Add the headers that the route has not set itself."""
        for name, value in headers.items():
            response.headers.setdefault(name, value)
        # Images do not need it, and an SVG file that is sent with a policy can
        # lose its inline styles.
        if response.mimetype == "text/html":
            response.headers.setdefault("Content-Security-Policy", policy)
        return response

    app.after_request(add_headers)
