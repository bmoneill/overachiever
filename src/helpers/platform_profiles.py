"""Saving and showing the profiles of linked platform accounts."""

from __future__ import annotations

from ..api.profile import Profile, ProfileAPIError
from ..api.psn import PSNProfileAPI
from ..api.steam import SteamProfileAPI
from ..api.xbox import XboxProfileAPI
from ..models import db
from ..models.platform_profile import PlatformProfile
from ..models.user import User
from . import image_cache
from .account_deletion import abort_if_deleted
from .platform import PLATFORM_PSN, PLATFORM_STEAM, PLATFORM_XBOX

# The column of ``users`` that holds the linked account of each platform.
ACCOUNT_COLUMNS: dict[int, str] = {
    PLATFORM_XBOX: "xuid",
    PLATFORM_STEAM: "steam_id",
    PLATFORM_PSN: "psn_id",
}

_APIS: dict[int, type] = {
    PLATFORM_XBOX: XboxProfileAPI,
    PLATFORM_STEAM: SteamProfileAPI,
    PLATFORM_PSN: PSNProfileAPI,
}


def save_profile(user: User, platform: int, fallback_name: str = "") -> bool:
    """
    Fetch the profile of a linked account and store it.

    :param fallback_name: Stored without a picture if the profile cannot be
        fetched.  Without it, nothing is stored in that case.
    :return: Whether the profile was fetched.
    """
    db.session.commit()
    account_id = getattr(user, ACCOUNT_COLUMNS[platform])
    try:
        # Not from the cache, which may hold an outdated picture.
        name, avatar_url = _APIS[platform]().fetch_profile(
            account_id, fresh=True
        )
        # A profile without a name is of no use.
        fetched = bool(name)
    except ProfileAPIError:
        fetched = False
    if not fetched:
        name, avatar_url = fallback_name, ""

    # Another user may have claimed the account while it was being fetched.
    # This locks the database, so that nobody can do so from now on.
    abort_if_deleted(user.id)
    db.session.refresh(user)
    if getattr(user, ACCOUNT_COLUMNS[platform]) != account_id:
        db.session.commit()
        return fetched

    # The account may have been taken over from other users.
    PlatformProfile.query.filter(
        PlatformProfile.platform == platform,
        PlatformProfile.account_id == account_id,
        PlatformProfile.user_id != user.id,
    ).delete()
    if name:
        db.session.merge(
            PlatformProfile(
                user_id=user.id,
                platform=platform,
                account_id=account_id,
                name=name,
                avatar_url=avatar_url,
                fetched=fetched,
            )
        )
    db.session.commit()

    if avatar_url:
        # Download now, so that the next page can show the picture.
        image_cache.fetch_image(avatar_url)
    return fetched


def delete_profile(user: User, platform: int) -> None:
    """Forget a stored profile of ``user``.  The caller commits."""
    PlatformProfile.query.filter_by(
        user_id=user.id, platform=platform
    ).delete()


def get_profile(user: User, platform: int) -> Profile | None:
    """
    Return the stored profile of a linked account.

    Never contacts the platform's API.
    """
    stored = db.session.get(PlatformProfile, (user.id, platform))
    account_id = getattr(user, ACCOUNT_COLUMNS[platform])
    if stored is None or stored.account_id != account_id:
        return None
    return Profile(
        platform_id=platform,
        name=stored.name,
        # Downloads the picture again if the cached file is gone.
        image_url=image_cache.try_get_image_path(stored.avatar_url) or "",
    )
