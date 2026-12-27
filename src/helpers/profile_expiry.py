"""
Deletion of retrieved platform profiles once they have been kept for a day.

The privacy policy promises this, so it must not depend on anyone linking an
account or saving a picture.  Any request to the site triggers it.
"""

from __future__ import annotations

import logging
import threading
import time

from flask import Flask
from sqlalchemy.exc import SQLAlchemyError

from ..models import db
from . import profile_fetches

# Seconds between checks, which every worker process makes on its own.
CHECK_INTERVAL: int = 10 * 60

log = logging.getLogger(__name__)

_lock = threading.Lock()
_last_check: float | None = None


def _is_due() -> bool:
    """Return whether it is time for a check, and count it if so."""
    global _last_check  # pylint: disable=global-statement
    now = time.monotonic()
    with _lock:
        if _last_check is not None and now - _last_check < CHECK_INTERVAL:
            return False
        _last_check = now
    return True


def delete_expired_profiles() -> None:
    """Delete expired profiles, unless that was checked recently."""
    if not _is_due():
        return
    try:
        profile_fetches.delete_expired()
    except SQLAlchemyError:
        # This has nothing to do with the page, and is attempted again later.
        db.session.rollback()
        log.exception("Could not delete expired platform profiles")


def init_app(app: Flask) -> None:
    """Check for expired profiles before requests to ``app`` are handled."""
    app.before_request(delete_expired_profiles)
