"""
Provides tools for reading trophies and profiles from the PlayStation Network.
"""

from __future__ import annotations

import re
from typing import Any

from psnawp_api import PSNAWP
from psnawp_api.models import User as PSNUser
from psnawp_api.models.trophies import PlatformType, Trophy, TrophyTitle

from ..helpers.image_cache import try_get_image_path
from ..helpers.platform import PLATFORM_PSN
from .achievement_api import AchievementAPI, AchievementData
from .profile import Profile, ProfileAPI, ProfileAPIError
from .psn_client import PSNError, psn_client

# PSN splits trophies between two services.  PSNAWP picks the service from a
# platform, and only maps PS5 to ``trophy2``, so PC titles must use PS5 too.
SERVICE_PLATFORMS: dict[str, PlatformType] = {
    "trophy": PlatformType.PS4,
    "trophy2": PlatformType.PS5,
}

TITLE_PAGE_SIZE = 200
TROPHY_PAGE_SIZE = 400

_ONLINE_ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]{2,15}")
_ACCOUNT_ID = re.compile(r"[0-9]{1,20}")
_TITLE_ID = re.compile(r"[A-Z]{4}[0-9]{5}_[0-9]{2}")

# Order in which avatar sizes are preferred.
_AVATAR_SIZES = ("l", "xl", "m", "s")


def _psn_user(psnawp: PSNAWP, account_id: str) -> PSNUser:
    """Return a PSNAWP user without spending a request on a lookup."""
    if not _ACCOUNT_ID.fullmatch(account_id):
        raise PSNError("Invalid PSN account ID.")
    return PSNUser(psnawp.authenticator, online_id="", account_id=account_id)


def fetch_trophy_titles(account_id: str) -> list[TrophyTitle]:
    """Return every title on the account's trophy list."""
    return psn_client.call(
        ("titles", account_id),
        lambda psnawp: list(
            _psn_user(psnawp, account_id).trophy_titles(
                page_size=TITLE_PAGE_SIZE
            )
        ),
    )


class PSNAchievementAPI(AchievementAPI):
    """Fetch PSN trophies.

    Parameters
    ----------
    service_name : str
        The PSN service that holds the title's trophies: ``"trophy"`` for
        PS3, PS4 and PS Vita, or ``"trophy2"`` for PS5 and PC.
    """

    def __init__(self, service_name: str = "trophy2") -> None:
        self.service_name = service_name

    def _fetch_trophies(
        self, title_id: str, account_id: str | None
    ) -> list[Trophy]:
        """Return a title's trophies, with progress if *account_id* is set."""
        platform = SERVICE_PLATFORMS.get(self.service_name)
        if platform is None:
            raise PSNError("Unknown PSN trophy service.")
        if not _TITLE_ID.fullmatch(title_id):
            raise PSNError("Invalid PSN title ID.")

        def fetch(psnawp: PSNAWP) -> list[Trophy]:
            """Read every trophy, including those in expansions."""
            options: dict[str, Any] = {
                "np_communication_id": title_id,
                "platform": platform,
                "trophy_group_id": "all",
                "page_size": TROPHY_PAGE_SIZE,
            }
            if account_id is not None:
                options["include_progress"] = True
            user = _psn_user(psnawp, account_id or "0")
            return list(user.trophies(**options))

        return psn_client.call(
            ("trophies", self.service_name, title_id, account_id), fetch
        )

    @staticmethod
    def _to_achievement(title_id: str, trophy: Trophy) -> AchievementData:
        """Convert a PSNAWP trophy into platform-agnostic data."""
        unlocked = bool(getattr(trophy, "earned", False))
        earned_at = getattr(trophy, "earned_date_time", None)
        earn_rate = getattr(trophy, "trophy_earn_rate", None)
        secret = bool(trophy.trophy_hidden) and not unlocked

        return AchievementData(
            platform_id=PLATFORM_PSN,
            platform_title_id=title_id,
            achievement_id=str(trophy.trophy_id),
            achievement_name=trophy.trophy_name or "",
            description="" if secret else trophy.trophy_detail or "",
            locked_description=(
                "Hidden trophy." if trophy.trophy_hidden else ""
            ),
            rarity=float(earn_rate) if earn_rate is not None else None,
            image_url=try_get_image_path(trophy.trophy_icon_url),
            unlocked=unlocked,
            time_unlocked=(
                earned_at.isoformat() if unlocked and earned_at else None
            ),
        )

    def get_user_achievements(self, user_id: str) -> list[AchievementData]:
        """Return every trophy across all of the user's titles.

        .. note::

           This needs at least two requests per title, so it can use up the
           request allowance.  Prefer ``get_user_achievements_for_title``.
        """
        achievements: list[AchievementData] = []
        for title in fetch_trophy_titles(user_id):
            api = PSNAchievementAPI(title.np_service_name or "")
            achievements.extend(
                api.get_user_achievements_for_title(
                    user_id, title.np_communication_id or ""
                )
            )
        return achievements

    def get_title_achievements(self, title_id: str) -> list[AchievementData]:
        """Return every trophy defined for *title_id*, all locked."""
        return [
            self._to_achievement(title_id, trophy)
            for trophy in self._fetch_trophies(title_id, None)
        ]

    def get_user_achievements_for_title(
        self, user_id: str, title_id: str
    ) -> list[AchievementData]:
        """Return all trophies for *title_id* with the user's progress."""
        return [
            self._to_achievement(title_id, trophy)
            for trophy in self._fetch_trophies(title_id, user_id)
        ]


class PSNProfileAPI(ProfileAPI):
    """Fetch PSN user profiles."""

    def resolve_online_id(self, online_id: str) -> str:
        """Return the permanent account ID for a PSN online ID.

        Raises :class:`ProfileAPIError` if it cannot be resolved.
        """
        if not _ONLINE_ID.fullmatch(online_id):
            raise ProfileAPIError("That is not a valid PSN online ID.")
        try:
            return psn_client.call(
                ("online_id", online_id.lower()),
                lambda psnawp: str(psnawp.user(online_id=online_id).account_id),
            )
        except PSNError as exc:
            raise ProfileAPIError(str(exc)) from exc

    @staticmethod
    def _fetch_profile(user_id: str, fresh: bool = False) -> dict[str, Any]:
        """Return the raw profile, or raise :class:`ProfileAPIError`."""
        try:
            return psn_client.call(
                ("profile", user_id),
                lambda psnawp: _psn_user(psnawp, user_id).profile(),
                fresh=fresh,
            )
        except PSNError as exc:
            raise ProfileAPIError(str(exc)) from exc

    def get_about_me(self, user_id: str) -> str:
        """Return the current "About Me" text of the given account ID.

        The cache is not used, so that recent changes are found.

        Raises :class:`ProfileAPIError` if the request fails.
        """
        return str(
            self._fetch_profile(user_id, fresh=True).get("aboutMe") or ""
        )

    def fetch_profile(
        self, user_id: str, fresh: bool = False
    ) -> tuple[str, str]:
        """Return the online ID and picture URL for the given account ID.

        With ``fresh``, a cached response is not used.

        Raises :class:`ProfileAPIError` if the request fails.
        """
        data = self._fetch_profile(user_id, fresh=fresh)
        avatars: dict[str, str] = {
            avatar.get("size", ""): avatar.get("url", "")
            for avatar in data.get("avatars") or []
        }
        avatar_url = next(
            (avatars[size] for size in _AVATAR_SIZES if avatars.get(size)), ""
        )
        return data.get("onlineId", ""), avatar_url

    def get_user_profile(self, user_id: str) -> Profile:
        """Return the PSN profile for the given account ID.

        Raises :class:`ProfileAPIError` like :meth:`fetch_profile`.
        """
        name, avatar_url = self.fetch_profile(user_id)
        return Profile(
            platform_id=PLATFORM_PSN,
            name=name,
            image_url=try_get_image_path(avatar_url) or "",
        )
