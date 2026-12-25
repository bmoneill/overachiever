"""Redirects to addresses that are part of the request."""

from __future__ import annotations

import re

# One slash, since "//host" and "/\host" lead to another website.  Browsers
# ignore some control characters, which could be used to hide a second slash.
_LOCAL_PATH = re.compile(r"/(?P<rest>(?![/\\])[^\x00-\x1f\x7f]*)")


def local_path_or(target: str | None, default: str) -> str:
    """
    Return ``target`` if it is a path on this website, else ``default``.

    Links to this website could otherwise be made to end on another one, where
    visitors do not expect to be.

    :param target: The address from the request, if there is one.
    :param default: The address to use instead.
    """
    match = _LOCAL_PATH.fullmatch(target or "")
    if match is None:
        return default
    # The fixed slash at the start is what keeps visitors on this website.
    return "/" + match["rest"]
