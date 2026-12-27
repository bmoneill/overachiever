"""Tests for :mod:`src.helpers.deleted_rows`.

``test_deletion_races.py`` covers the requests this is for.
"""

from __future__ import annotations

import logging

import pytest
from flask import Flask
from sqlalchemy.orm.exc import ObjectDeletedError, StaleDataError

from src import app as src_app
from src.helpers import deleted_rows

ERRORS = [ObjectDeletedError(None, "gone"), StaleDataError("gone")]


@pytest.mark.parametrize("error", ERRORS)
def test_answers_with_404(
    error: Exception, caplog: pytest.LogCaptureFixture
) -> None:
    """The error is logged, since it could also have another cause."""
    app = Flask(__name__)
    deleted_rows.init_app(app)

    @app.route("/")
    def index() -> None:
        """Use a row that is gone."""
        raise error

    with caplog.at_level(logging.WARNING):
        response = app.test_client().get("/")

    assert response.status_code == 404
    assert "This has been deleted." in response.text
    assert caplog.records[-1].exc_info[1] is error


def test_application_uses_it() -> None:
    """The real application handles both errors."""
    handlers = src_app.error_handler_spec[None][None]

    assert {ObjectDeletedError, StaleDataError} <= set(handlers)
