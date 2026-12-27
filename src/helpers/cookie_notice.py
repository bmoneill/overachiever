"""The notice that tells visitors which cookies the site uses."""

from __future__ import annotations

from datetime import timedelta

from flask import Flask, Response, current_app, request

from .persistent_login import REMEMBER_DAYS

# Set once a visitor has closed the notice, so that it stays closed.
COOKIE_NAME: str = "cookie_notice"
COOKIE_AGE: timedelta = timedelta(days=180)


def dismiss(response: Response) -> None:
    """
    Remember in the browser that the visitor has closed the notice.

    :param response: The response that sets the cookie.
    """
    response.set_cookie(
        COOKIE_NAME,
        "1",
        max_age=COOKIE_AGE,
        secure=current_app.config["SESSION_COOKIE_SECURE"],
        httponly=True,
        samesite="Lax",
    )


def _template_values() -> dict[str, object]:
    """Return what the templates need to show the notice."""
    return {
        "show_cookie_notice": COOKIE_NAME not in request.cookies,
        "remember_days": REMEMBER_DAYS,
    }


def init_app(app: Flask) -> None:
    """Make the notice available to the templates of ``app``."""
    app.context_processor(_template_values)
