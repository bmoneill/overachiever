"""
Pages for addresses that do not exist and for errors of the server.

All other errors keep the plain page that comes with Werkzeug.
"""

from __future__ import annotations

from flask import Flask, current_app, render_template, request
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.exceptions import InternalServerError, NotFound


def _not_found(error: NotFound) -> tuple[str, int] | NotFound:
    """
    Show what was not found, below the usual navigation.

    :param error: Its description is shown to the visitor.
    """
    # Nobody sees the page of a missing image, and there can be many of them.
    if request.endpoint == "static":
        return error
    try:
        return render_template("404.html", message=error.description), 404
    except SQLAlchemyError:
        # The navigation names the user, whose account may be what is gone.
        return error


def _server_error(_error: InternalServerError) -> tuple[str, int]:
    """
    Show an apology that does not depend on anything that may have failed.

    ``render_template`` would load the user from the database for every page.
    """
    return current_app.jinja_env.get_template("500.html").render(), 500


def init_app(app: Flask) -> None:
    """Show these pages for the errors of ``app``."""
    app.register_error_handler(404, _not_found)
    app.register_error_handler(500, _server_error)
