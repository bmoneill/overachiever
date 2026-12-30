"""
The logos of the platforms, which every deployment has to add itself.

They are trademarks, so they are not part of the repository.  Pages show the
name of a platform instead while its icon is missing.
"""

from __future__ import annotations

import os

from flask import Flask

STATIC_DIR = os.path.join(os.path.dirname(__file__), "..", "static")


def has_platform_icon(slug: str) -> bool:
    """
    Return whether there is an icon for a platform.

    :param slug: Name of the platform, as in its addresses.
    """
    return os.path.isfile(os.path.join(STATIC_DIR, f"{slug}.svg"))


def init_app(app: Flask) -> None:
    """Let the templates of ``app`` ask for icons, also within macros."""
    app.add_template_global(has_platform_icon)
