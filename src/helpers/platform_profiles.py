"""Saving and showing the profiles of linked platform accounts."""

from __future__ import annotations

from ..api.profile import Profile, ProfileAPIError
from ..api.psn import PSNProfileAPI
from ..api.steam import SteamProfileAPI
from ..api.xbox import XboxProfileAPI
from ..models import db
from ..models.platform_profile import PlatformProfile
from ..models.user import User
from . import image_cache, profile_fetches
from .account_deletion import abort_if_deleted
from .avatar_files import remove_unused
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

    Each account is queried at most once a day.  In between, the last answer
    is stored instead.

    :param fallback_name: Stored without a picture if the profile cannot be
        fetched.  Without it, nothing is stored in that case.
    :return: Whether the profile is known.
    """
    db.session.commit()
    # Read now: the commits below expire ``user``, which cannot be loaded
    # again if it gets deleted meanwhile.
    user_id = user.id
    account_id = getattr(user, ACCOUNT_COLUMNS[platform])
    queried = profile_fetches.claim(platform, account_id)
    # Pictures that may not be used anymore once this is done.
    old_urls: list[str] = []
    if queried:
        old_urls.append(profile_fetches.last_result(platform, account_id)[1])
        name, avatar_url = _query(platform, account_id)
    else:
        name, avatar_url = profile_fetches.last_result(platform, account_id)
    # A profile without a name is of no use.
    fetched = bool(name)
    if not fetched:
        name, avatar_url = fallback_name, ""

    # Another user may have claimed the account while it was being fetched.
    # This locks the database, so that nobody can do so from now on.
    abort_if_deleted(user_id)
    db.session.refresh(user)
    if getattr(user, ACCOUNT_COLUMNS[platform]) != account_id:
        db.session.commit()
        return fetched

    # The account may have been taken over from other users.
    others = PlatformProfile.query.filter(
        PlatformProfile.platform == platform,
        PlatformProfile.account_id == account_id,
        PlatformProfile.user_id != user.id,
    )
    old_urls.extend(row.avatar_url for row in others)
    others.delete()
    if name:
        stored = db.session.get(PlatformProfile, (user.id, platform))
        if stored is not None:
            old_urls.append(stored.avatar_url)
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

    if queried and avatar_url:
        # Download now, so that the next page can show the picture.  The
        # picture may have changed even if its URL has not.
        image_cache.refresh_image(avatar_url)
    remove_unused(old_urls)
    return fetched


def _query(platform: int, account_id: str) -> tuple[str, str]:
    """
    Ask the platform for a profile that :func:`profile_fetches.claim` allowed.

    :return: The name and picture URL, both empty if that failed.
    """
    try:
        # Not from the cache, which may hold an outdated picture.
        name, avatar_url = _APIS[platform]().fetch_profile(
            account_id, fresh=True
        )
    except ProfileAPIError:
        name, avatar_url = "", ""
    if name:
        profile_fetches.record(platform, account_id, name, avatar_url)
    else:
        profile_fetches.release(platform, account_id)
        avatar_url = ""
    return name, avatar_url


def delete_profile(user: User, platform: int) -> str:
    """
    Forget a stored profile of ``user``.  The caller commits.

    It also stops being the profile picture.

    :return: The URL of its picture, to pass to
        :func:`~.avatar_files.remove_unused` after committing.
    """
    if user.avatar_platform == platform:
        user.avatar_platform = None
    stored = db.session.get(PlatformProfile, (user.id, platform))
    if stored is None:
        return ""
    avatar_url = stored.avatar_url
    db.session.delete(stored)
    return avatar_url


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
        image_url=_image_path(stored.avatar_url),
    )


def _image_path(avatar_url: str) -> str:
    """Return the path that pages show a picture from, or an empty string."""
    # Downloads the picture again if the cached file is gone.
    path = image_cache.try_get_image_path(avatar_url)
    if not path:
        return ""
    # Browsers keep static files for long, so the path has to change with the
    # picture.
    version = image_cache.image_version(avatar_url)
    return f"{path}?v={version}" if version else path
