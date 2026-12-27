"""Route for closing the cookie notice."""

from __future__ import annotations

from flask import redirect, request, url_for
from werkzeug.wrappers import Response

from .. import app
from ..helpers.cookie_notice import dismiss
from ..helpers.redirects import local_path_or


@app.route("/cookie-notice", methods=["POST"])
def dismiss_cookie_notice() -> Response:
    """
    Close the cookie notice and return to the page it was closed on.

    There is no CSRF token, because creating one would set a session cookie for
    every visitor.  :mod:`src.helpers.cross_site` still rejects other websites.
    """
    target = local_path_or(request.form.get("next"), url_for("index"))
    response = redirect(target)
    dismiss(response)
    return response
