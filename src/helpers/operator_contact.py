"""
The contact named in the Terms of Service and the Privacy Policy.

Everyone who runs this application publishes both documents under their own
name, so whom to contact is configured with ``OPERATOR_CONTACT``.
"""

from __future__ import annotations

import os
from html import escape

# Stands for the contact in src/static/tos.md and privacy.md.
PLACEHOLDER: str = "{contact}"

# Completes "For questions, contact: ...".
DEFAULT_CONTACT: str = "the operator of this website"


def get_operator_contact() -> str:
    """Return ``OPERATOR_CONTACT``, or a general description if unset."""
    return os.environ.get("OPERATOR_CONTACT", "").strip() or DEFAULT_CONTACT


def insert_contact(html: str) -> str:
    """
    Replace the placeholder in a document with the contact.

    :param html: The document as HTML.  The contact is escaped to match.
    """
    return html.replace(PLACEHOLDER, escape(get_operator_contact()))
