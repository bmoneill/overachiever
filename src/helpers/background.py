"""Work that continues after the request has been answered."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from flask import copy_current_request_context, current_app


def run_in_background(function: Callable[..., None], *args: Any) -> None:
    """
    Call ``function`` in a thread of its own, and log it if that fails.

    Use this if the time until the answer must not depend on what is done.  The
    function has its own database session.  Pass it plain values rather than
    rows, which belong to the session of the request.

    :param function: What to call.
    :param args: Its arguments.
    """

    @copy_current_request_context
    def run() -> None:
        """Call the function with a copy of the request."""
        try:
            function(*args)
        except Exception:
            current_app.logger.exception("A background task failed")

    threading.Thread(target=run, daemon=True).start()
