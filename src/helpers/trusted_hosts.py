"""
Configuration of the host names the application answers to.

The ``Host`` header is chosen by the client, and Flask uses it to build
absolute URLs such as email verification links.  Requests for any other host
are rejected with ``400 Bad Request``.

Only ``localhost`` is allowed by default.  Set ``TRUSTED_HOSTS`` to a
comma-separated list to serve the application under other names.  A leading dot
(``.example.com``) also allows all subdomains.
"""

from __future__ import annotations

import os

DEFAULT_TRUSTED_HOSTS: tuple[str, ...] = ("localhost",)


def get_trusted_hosts() -> list[str]:
    """
    Return the host names from ``TRUSTED_HOSTS``, or the defaults if unset.

    :return: Host names in the format of Flask's ``TRUSTED_HOSTS`` setting.
    """
    configured = os.environ.get("TRUSTED_HOSTS", "").split(",")
    hosts = [host.strip() for host in configured if host.strip()]
    return hosts or list(DEFAULT_TRUSTED_HOSTS)
