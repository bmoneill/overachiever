"""Deletion of cached avatar pictures that nothing uses anymore."""

from __future__ import annotations

from collections.abc import Iterable

from ..models import db
from ..models.achievement import Achievement
from ..models.platform_profile import PlatformProfile
from ..models.profile_fetch import ProfileFetch
from ..models.title import Title
from . import image_cache


def remove_unused(avatar_urls: Iterable[str]) -> None:
    """
    Delete the cached files of those pictures that are no longer used.

    Call this after committing the change that stopped using them.
    """
    for url in set(avatar_urls):
        if url and not _is_used(url):
            image_cache.remove_image(url)


def _is_used(url: str) -> bool:
    """Return whether anything still shows or may show the picture."""
    if PlatformProfile.query.filter_by(avatar_url=url).first():
        return True
    if ProfileFetch.query.filter_by(avatar_url=url).first():
        return True
    # Games and achievements share the cache, and store paths to it.
    file_name = image_cache.file_name(url)
    return any(
        db.session.query(model)
        .filter(model.image_url.endswith(file_name))
        .first()
        for model in (Title, Achievement)
    )
