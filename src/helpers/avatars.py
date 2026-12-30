"""
Profile pictures, which are taken from linked platform accounts.

Users choose which platform's picture to use.  Only the platform is stored, so
there is no way to upload a picture or to point to one.
"""

from __future__ import annotations

from collections.abc import Iterable

from ..api.profile import Profile
from ..models import db
from ..models.user import User
from .account_deletion import abort_if_deleted
from .platform import (
    ACCOUNT_COLUMNS,
    PLATFORM_PSN,
    PLATFORM_STEAM,
    PLATFORM_XBOX,
)
from .platform_profiles import get_profile, save_profile
from .rate_limit import allow

# The order in which the choices are offered.
_PLATFORMS: tuple[int, ...] = (PLATFORM_XBOX, PLATFORM_STEAM, PLATFORM_PSN)

# How often per hour a user may try to have the picture retrieved anew.  A
# successful retrieval blocks further ones for a day, see profile_fetches.py,
# so this is about failing ones.
REFRESH_LIMIT: int = 10


def get_avatar_choices(user: User) -> list[Profile]:
    """
    Return the profiles of all linked accounts of ``user``.

    This includes accounts whose picture is not known, since choosing one is
    what retrieves it.  Their profile has no picture, and maybe no name.
    """
    return [
        get_profile(user, platform) or Profile(platform_id=platform, name="")
        for platform in _PLATFORMS
        if _is_linked(user, platform)
    ]


def get_avatar_url(user: User) -> str | None:
    """
    Return the path of the picture that ``user`` has chosen.

    :return: ``None`` if the user has not chosen one, or if the account it
        came from is no longer linked.
    """
    if user.avatar_platform is None:
        return None
    profile = get_profile(user, user.avatar_platform)
    if profile is None:
        return None
    return profile.image_url or None


def get_avatar_urls(users: Iterable[User]) -> dict[int, str | None]:
    """Return the chosen picture of each of ``users``, by user ID."""
    return {user.id: get_avatar_url(user) for user in users}


def set_avatar(user: User, platform: int | None) -> bool:
    """
    Use the picture of a linked account as the profile picture of ``user``.

    The picture is retrieved anew first if that has not happened in the last
    day, so choosing the same platform again picks up a changed picture.
    Otherwise, or if that fails, the stored picture is used.

    :param platform: The platform to take the picture from, or ``None`` to
        have no picture.
    :return: Whether the choice was saved.  It is not if no picture of a
        linked account is available on that platform.
    """
    # Both of the calls below need a session without changes.
    db.session.commit()
    user_id = user.id
    if platform is not None:
        if not _is_linked(user, platform):
            return False
        if allow(f"avatar:{user_id}", REFRESH_LIMIT):
            save_profile(user, platform)

    abort_if_deleted(user_id)
    # The account may have been unlinked or claimed in the meantime.
    db.session.refresh(user)
    if platform is not None:
        profile = get_profile(user, platform)
        if profile is None or not profile.image_url:
            db.session.commit()
            return False
    user.avatar_platform = platform
    db.session.commit()
    return True


def _is_linked(user: User, platform: int) -> bool:
    """Return whether ``user`` has an account of ``platform`` linked."""
    return getattr(user, ACCOUNT_COLUMNS[platform]) is not None
