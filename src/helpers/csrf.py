"""Cross-site request forgery (CSRF) protection for form routes."""

from collections.abc import Callable
from functools import wraps
from typing import Any

from flask import Flask, flash, redirect, url_for
from flask_wtf.csrf import CSRFError, CSRFProtect

View = Callable[..., Any]

csrf = CSRFProtect()


def init_app(app: Flask) -> None:
    """Set up CSRF tokens and restrict cookies to same-site requests.

    Tokens are only checked on routes that use :func:`csrf_required`.  The
    ``SameSite`` setting protects the remaining forms, because browsers then
    leave the login cookies out of form posts made by other sites.

    Tokens last as long as the session.  With a time limit, logging out from a
    page that has been open for a while would fail.
    """
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["REMEMBER_COOKIE_SAMESITE"] = "Lax"
    app.config["WTF_CSRF_CHECK_DEFAULT"] = False
    app.config["WTF_CSRF_TIME_LIMIT"] = None
    csrf.init_app(app)


def csrf_required(redirect_to: str) -> Callable[[View], View]:
    """Reject requests without a valid CSRF token.

    Rejected requests are redirected to the *redirect_to* endpoint with a
    message.  The form must include a ``csrf_token`` field.
    """

    def decorator(view: View) -> View:
        """Wrap *view* with the token check."""

        @wraps(view)
        def wrapped(*args: Any, **kwargs: Any) -> Any:
            """Check the token, then call the view."""
            try:
                csrf.protect()
            except CSRFError:
                flash("This form has expired. Please try again.", "error")
                return redirect(url_for(redirect_to))
            return view(*args, **kwargs)

        return wrapped

    return decorator
