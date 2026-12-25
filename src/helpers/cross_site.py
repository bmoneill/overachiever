"""
Rejection of requests made by other websites.

Other websites can make a visitor's browser submit forms to this one, together
with the visitor's session.  Browsers state where a request comes from in
headers that websites cannot change, so such requests are easy to tell apart.

This covers every route.  Routes can require a token in addition, for which see
:mod:`src.helpers.csrf`.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from flask import Flask, Request, abort, request

_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})


def is_cross_site(req: Request) -> bool:
    """
    Return whether a request was made by a page of another website.

    ``Sec-Fetch-Site`` is sent by all current browsers, but only over HTTPS and
    to localhost.  ``Origin`` covers the remaining cases.  If both are missing,
    the request was not made by a browser and there is no session to abuse.

    :param req: The request to check.
    """
    fetch_site = req.headers.get("Sec-Fetch-Site")
    if fetch_site is not None:
        # "none" means that the user started the request, e.g. by reloading.
        return fetch_site not in ("same-origin", "none")

    origin = req.headers.get("Origin")
    if origin is not None:
        # The scheme may differ, since a proxy in front of us handles HTTPS.
        try:
            return urlsplit(origin).netloc.lower() != req.host.lower()
        except ValueError:
            return True

    return False


def _reject_cross_site_requests() -> None:
    """Abort requests from other websites that could change something."""
    if request.method not in _SAFE_METHODS and is_cross_site(request):
        abort(403, "This request was made by another website.")


def init_app(app: Flask) -> None:
    """Check every request to ``app`` before it is handled."""
    app.before_request(_reject_cross_site_requests)
