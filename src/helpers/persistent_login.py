"""Settings for staying logged in after the browser has been closed."""

from __future__ import annotations

from datetime import timedelta

from flask import Flask

# How long "Remember me" lasts, counted from logging in.  The login page, the
# cookie notice and src/static/privacy.md state this too.
REMEMBER_DAYS: int = 30


def init_app(app: Flask) -> None:
    """
    Configure the cookie that Flask-Login sets for "Remember me".

    Call this after ``SESSION_COOKIE_SECURE`` has been set, since the remember
    cookie logs a user in just like the session cookie does.  ``SameSite`` is
    set in :mod:`src.helpers.csrf`.

    :param app: The application to configure.
    """
    app.config["REMEMBER_COOKIE_DURATION"] = timedelta(days=REMEMBER_DAYS)
    app.config["REMEMBER_COOKIE_SECURE"] = app.config["SESSION_COOKIE_SECURE"]
    app.config["REMEMBER_COOKIE_HTTPONLY"] = True
