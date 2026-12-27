"""Saving and showing the profiles of linked platform accounts."""

from __future__ import annotations

from werkzeug.exceptions import NotFound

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
from .platform_links import profile_url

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
    is stored instead.  A query does not count if it or the download of the
    picture failed.

    :param fallback_name: Stored without a picture if the profile cannot be
        fetched.  Without it, nothing is stored in that case.
    :return: Whether the profile is known.
    """
    db.session.commit()
    # Read now: the commits below expire ``user``, which cannot be loaded
    # again if it gets deleted meanwhile.
    user_id = user.id
    account_id = getattr(user, ACCOUNT_COLUMNS[platform])
    if account_id is None:
        # Another request has unlinked the account in the meantime.
        return False
    name = avatar_url = ""
    claimed = profile_fetches.claim(platform, account_id)
    if not claimed:
        name, avatar_url = profile_fetches.last_result(platform, account_id)
        if not name and _is_stored(user_id, platform, account_id):
            # Another request is waiting for the answer and will store it.
            return True
    # Without a stored profile, that other request may be one of a previous
    # holder of the account, which does not store anything for this user.
    queried = not name
    downloaded = True
    if queried:
        name, avatar_url = _query(platform, account_id)
        if avatar_url:
            # Download now, so that the next page can show the picture.  The
            # picture may have changed even if its URL has not.
            downloaded = image_cache.refresh_image(avatar_url)
    # A profile without a name is of no use.
    fetched = bool(name)

    # Another user may have claimed the account while it was being fetched.
    # This locks the database, so that nobody can do so from now on.
    try:
        abort_if_deleted(user_id)
    except NotFound:
        if claimed:
            profile_fetches.release(platform, account_id)
            db.session.commit()
        remove_unused([avatar_url])
        raise
    if queried and fetched and downloaded:
        profile_fetches.record(platform, account_id, name, avatar_url)
    elif claimed:
        profile_fetches.release(platform, account_id)

    # Pictures that may not be used anymore once this is done.
    urls = [avatar_url]
    db.session.refresh(user)
    if getattr(user, ACCOUNT_COLUMNS[platform]) == account_id:
        urls += _store(
            PlatformProfile(
                user_id=user_id,
                platform=platform,
                account_id=account_id,
                name=name or fallback_name,
                avatar_url=avatar_url,
                fetched=fetched,
            )
        )
    db.session.commit()
    remove_unused(urls)
    return fetched


def _is_stored(user_id: int, platform: int, account_id: str) -> bool:
    """Return whether the user has the fetched profile of an account."""
    stored = db.session.get(PlatformProfile, (user_id, platform))
    return (
        stored is not None
        and stored.account_id == account_id
        and stored.fetched
    )


def _query(platform: int, account_id: str) -> tuple[str, str]:
    """
    Ask the platform for a profile.

    :return: The name and picture URL, both empty if that failed.
    """
    try:
        # Not from the cache, which may hold an outdated picture.
        name, avatar_url = _APIS[platform]().fetch_profile(
            account_id, fresh=True
        )
    except ProfileAPIError:
        return "", ""
    return (name, avatar_url) if name else ("", "")


def _store(profile: PlatformProfile) -> list[str]:
    """
    Store a profile, and take its account over from other users.

    A picture that could not be downloaded does not replace one that works.
    The caller has locked the database, and commits.

    :param profile: What to store.  Without a name, nothing is.
    :return: The URLs of the pictures that were stored before.
    """
    others = PlatformProfile.query.filter(
        PlatformProfile.platform == profile.platform,
        PlatformProfile.account_id == profile.account_id,
        PlatformProfile.user_id != profile.user_id,
    )
    urls = [row.avatar_url for row in others]
    others.delete()
    if not profile.name:
        return urls

    # Read again, since it may have changed before the database was locked.
    stored = db.session.get(
        PlatformProfile,
        (profile.user_id, profile.platform),
        populate_existing=True,
    )
    if stored is not None:
        urls.append(stored.avatar_url)
        if (
            stored.account_id == profile.account_id
            and profile.avatar_url
            and not image_cache.check_image(profile.avatar_url)
            and image_cache.check_image(stored.avatar_url)
        ):
            profile.avatar_url = stored.avatar_url
    db.session.merge(profile)
    return urls


def delete_profile(user: User, platform: int) -> str:
    """
    Forget a stored profile of ``user``.  The caller commits.

    It also stops being the profile picture.

    :return: The URL of its picture, to pass to
        :func:`~.avatar_files.remove_unused` after committing.
    """
    # Not by comparing the choice that was loaded with ``user``, since another
    # request may have saved one after that.
    User.query.filter(
        User.id == user.id, User.avatar_platform == platform
    ).update({"avatar_platform": None})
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
        url=profile_url(platform, account_id, stored.name),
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
