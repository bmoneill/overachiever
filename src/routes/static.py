"""Static files route."""

import os

from flask import make_response, send_from_directory
from werkzeug.utils import safe_join

from .. import app
from ..helpers.image_types import get_image_type


@app.route("/static/<path:filename>")
def static(filename):
    """Serve static files."""
    directory = os.path.join(app.root_path, "static")
    # Cached images have no file extension.  Browsers are told not to guess
    # types, see helpers/security_headers.py, so they need the right one.
    media_type = None
    if filename.startswith("img/"):
        media_type = get_image_type(safe_join(directory, filename))
    resp = make_response(
        send_from_directory(directory, filename, mimetype=media_type)
    )
    resp.headers["Cache-Control"] = "max-age=1209600"
    return resp
