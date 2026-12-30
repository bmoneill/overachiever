"""Health check route."""

from __future__ import annotations

from flask import Response

from .. import app


@app.route("/health")
def health() -> Response:
    """
    Tell a monitoring program that the site answers requests.

    This runs often, so it uses neither the database nor the platform APIs.
    """
    response = Response("ok\n", mimetype="text/plain")
    response.headers["Cache-Control"] = "no-store"
    return response
