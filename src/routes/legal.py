"""Routes for the Terms of Service and the Privacy Policy."""

from __future__ import annotations

import os

from flask import render_template

from .. import app
from ..helpers.markdown_page import render_markdown
from ..helpers.operator_contact import insert_contact


def _legal_page(filename: str, title: str) -> str:
    """
    Render one of the documents in the static folder as a page.

    :param filename: Name of the Markdown file.
    :param title: Title of the page.
    """
    path = os.path.join(app.root_path, "static", filename)
    with open(path, encoding="utf-8") as document:
        content = insert_contact(render_markdown(document.read()))
    return render_template("legal.html", title=title, content=content)


@app.route("/terms")
def terms_of_service() -> str:
    """Show the Terms of Service."""
    return _legal_page("tos.md", "Terms of Service")


@app.route("/privacy")
def privacy_policy() -> str:
    """Show the Privacy Policy."""
    return _legal_page("privacy.md", "Privacy Policy")
