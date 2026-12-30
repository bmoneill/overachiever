"""
Answer to requests whose data is deleted while they are being handled.

After each commit, SQLAlchemy loads a row again as soon as it is used.  This
fails if another request has deleted the row, for example because the user has
deleted their account.  The same goes for updating such a row.

This only covers rows that a request has loaded.  New rows can be saved even if
the user they belong to is gone, for which see
:func:`src.helpers.account_deletion.abort_if_deleted`.
"""

from __future__ import annotations

from flask import Flask, current_app
from flask.typing import ResponseReturnValue
from sqlalchemy.orm.exc import ObjectDeletedError, StaleDataError
from werkzeug.exceptions import NotFound


def _answer_not_found(error: Exception) -> ResponseReturnValue:
    """Answer with a 404 instead of a server error, but keep a record of it."""
    current_app.logger.warning(
        "A row was deleted during the request", exc_info=error
    )
    # Shown like any other 404.
    return current_app.handle_http_exception(NotFound("This has been deleted."))


def init_app(app: Flask) -> None:
    """Handle rows that were deleted by another request."""
    app.register_error_handler(ObjectDeletedError, _answer_not_found)
    app.register_error_handler(StaleDataError, _answer_not_found)
