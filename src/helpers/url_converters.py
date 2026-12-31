"""Converters for the variable parts of addresses."""

from __future__ import annotations

from flask import Flask
from werkzeug.routing import BaseConverter


class SlashedIdConverter(BaseConverter):
    """A platform's ID, which may contain slashes anywhere.

    Werkzeug's ``path`` converter does not accept one that starts with a slash.
    """

    regex = ".+?"
    part_isolating = False


def init_app(app: Flask) -> None:
    """Make the converters available to routes, as ``<slashed:name>``."""
    app.url_map.converters["slashed"] = SlashedIdConverter
