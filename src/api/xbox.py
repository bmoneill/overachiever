"""
Provides tools for interacting with the Xbox OpenXBL API.
"""

import os
from urllib.parse import quote

import requests

from ..helpers.image_cache import get_image_path
from ..helpers.platform import PLATFORM_XBOX, X360_MEDIA_TYPES
from ..helpers.x360_icons import fill_x360_icons
from .achievement_api import (
    AchievementAPI,
    AchievementAPIError,
    AchievementData,
)
from .api_request import make_request
from .openxbl_limit import is_rate_limit_notice
from .profile import Profile, ProfileAPI, ProfileAPIError
from .quota import OPENXBL_HOURLY_LIMIT, spend_quota

OPENXBL_API_KEY = os.environ.get("OPENXBL_API_KEY")
OPENXBL_BASE_URL = "https://api.xbl.io"


def _normalize_x360_achievement(a: dict) -> dict:
    """Convert an Xbox 360 achievement dict into the modern schema so the
    template can render both formats identically.
    """
    image_url = a.get("imageResolved") or ""
    gamerscore = a.get("gamerscore")

    normalized = {
        "id": a.get("id", ""),
        "name": a.get("name", ""),
        "description": a.get("description", ""),
        "lockedDescription": a.get("lockedDescription", ""),
        "progressState": "Achieved" if a.get("unlocked") else "NotStarted",
        "mediaAssets": [{"url": image_url}] if image_url else [],
        "rewards": (
            [{"value": str(gamerscore)}] if gamerscore is not None else []
        ),
        "progression": {},
        "unlocked": a.get("unlocked", False),
        "titleAssociations": a.get("titleAssociations", []),
        "rarity": a.get("rarity"),
    }

    time_unlocked = a.get("timeUnlocked")
    if time_unlocked:
        normalized["progression"]["timeUnlocked"] = time_unlocked

    return normalized


def _path_segment(value: str) -> str:
    """Encode user input for use as a single OpenXBL path segment.

    Characters that could make the value span several segments are rejected
    rather than encoded, because the remote server may decode the path before
    routing it.  Otherwise a value such as ``../clubs`` would reach another
    endpoint with our API key.

    Raises :class:`AchievementAPIError` if the value is not usable.
    """
    if (
        value in ("", ".", "..")
        or not value.isprintable()
        or any(char in value for char in "/\\?%")
    ):
        raise AchievementAPIError("Invalid characters in Xbox request.")
    return quote(value, safe="")


def _achievement_list(content: object) -> list[dict]:
    """Return the achievements in an OpenXBL response.

    Raises :class:`AchievementAPIError` if it has no list of them, which must
    not be mistaken for there being none.
    """
    achievements = (
        content.get("achievements") if isinstance(content, dict) else None
    )
    if not isinstance(achievements, list):
        raise AchievementAPIError("OpenXBL did not report the achievements.")
    return achievements


def _has_more_pages(content: dict) -> bool:
    """Return whether an OpenXBL response holds only part of a list."""
    paging = content.get("pagingInfo")
    return isinstance(paging, dict) and bool(paging.get("continuationToken"))


def xbl_get(path: str, fresh: bool = False) -> dict:
    """Make an authenticated GET request to the OpenXBL API.

    Responses are cached for a while.  Pass ``fresh`` to bypass the cache.

    Returns the unwrapped ``"content"`` payload on success.
    Raises :class:`AchievementAPIError` on failure.
    """
    if not OPENXBL_API_KEY:
        raise AchievementAPIError(
            "OPENXBL_API_KEY is not set. Please add it to your .env file."
        )

    headers = {
        "X-Authorization": OPENXBL_API_KEY,
        "Accept": "application/json",
    }

    try:
        resp = make_request(
            f"{OPENXBL_BASE_URL}{path}",
            headers=headers,
            before_send=lambda: spend_quota("openxbl", OPENXBL_HOURLY_LIMIT),
            fresh=fresh,
            is_failure=is_rate_limit_notice,
        )
        resp.raise_for_status()
        data = resp.json()
    except requests.exceptions.RequestException as exc:
        if hasattr(exc, "response") and exc.response is not None:
            raise AchievementAPIError(
                f"OpenXBL returned status {exc.response.status_code}. "
                "Check that the XUID is correct."
            ) from exc
        raise AchievementAPIError("Failed to reach OpenXBL.") from exc

    if is_rate_limit_notice(resp):
        raise AchievementAPIError(
            "OpenXBL's rate limit was reached. Please try again later."
        )

    # The OpenXBL API wraps responses in {"content": ..., "code": ...}.
    # Unwrap if present, otherwise return the raw data.
    if isinstance(data, dict) and "content" in data:
        return data["content"]
    return data


class XboxAchievementAPI(AchievementAPI):
    """Fetch Xbox achievements from the OpenXBL API.

    Parameters
    ----------
    xuid : str, optional
        A default Xbox User ID used by methods that don't accept a
        ``user_id`` parameter (``get_title_achievements`` and
        ``get_achievement``).  The OpenXBL API always requires *some*
        user context, so these methods will raise
        :class:`AchievementAPIError` if no default XUID was provided.
    media_type : str, optional
        The media type string (e.g. ``"Xbox360Game"``).  Used to
        determine whether Xbox 360 normalisation is required.
    """

    def __init__(self, xuid: str | None = None, media_type: str = ""):
        self.xuid = xuid
        self.media_type = media_type
        self.is_x360 = media_type in X360_MEDIA_TYPES
        self._cache: dict[str, list[AchievementData]] = {}
        self.game_name: str | None = None

    # -----------------------------------------------------------------
    # Internal helpers
    # -----------------------------------------------------------------

    def _require_xuid(self) -> str:
        """Return ``self.xuid`` or raise if it was not set."""
        if not self.xuid:
            raise AchievementAPIError(
                "A default XUID is required for this operation. "
                "Pass xuid to the XboxAchievementAPI constructor."
            )
        return self.xuid

    def _fetch_raw_achievements(self, xuid: str, title_id: str) -> list[dict]:
        """Fetch raw achievement dicts from the OpenXBL API."""
        title_id = _path_segment(title_id)
        if self.is_x360:
            content = xbl_get(f"/v2/achievements/x360/{xuid}/title/{title_id}")
            title_content = xbl_get(
                f"/v2/achievements/player/{xuid}/title/{title_id}"
            )
        else:
            content = xbl_get(f"/v2/achievements/player/{xuid}/{title_id}")

        raw = _achievement_list(content)
        # Xbox 360 achievements cannot be removed, and the two lists they come
        # from are not known to be complete.
        self.complete_list = not (self.is_x360 or _has_more_pages(content))

        if self.is_x360:
            title_raw = _achievement_list(title_content)
            fill_x360_icons(title_id, raw + title_raw)
            player = [_normalize_x360_achievement(a) for a in raw]
            title = [_normalize_x360_achievement(a) for a in title_raw]
            player_ids = {a["id"] for a in player}
            raw = player + [a for a in title if a["id"] not in player_ids]

        return raw

    def _build_achievements(
        self, xuid: str, title_id: str
    ) -> list[AchievementData]:
        """Fetch, parse, and cache achievements for a *user + title* pair."""
        cache_key = f"{xuid}:{title_id}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        raw_list = self._fetch_raw_achievements(xuid, title_id)

        achievements: list[AchievementData] = []
        for raw in raw_list:
            # Grab the game name from the first achievement that has one.
            if self.game_name is None:
                assocs = raw.get("titleAssociations", [])
                if assocs:
                    self.game_name = assocs[0].get("name")

            achievements.append(self._parse_achievement(raw, int(title_id)))

        # Fix up game_name for achievements parsed before it was discovered.
        if self.game_name:
            for a in achievements:
                if not a.game_name:
                    a.game_name = self.game_name

        self._cache[cache_key] = achievements
        return achievements

    def _parse_achievement(self, raw: dict, title_id: int) -> AchievementData:
        """Convert a single raw achievement dict into an ``AchievementData``."""
        media_assets = raw.get("mediaAssets") or []
        image_url = media_assets[0].get("url", "") if media_assets else ""

        rewards = raw.get("rewards") or []
        try:
            gamerscore = int(rewards[0]["value"]) if rewards else None
        except (ValueError, KeyError, IndexError):
            gamerscore = None

        rarity = raw.get("rarity")
        rarity_pct = None
        if isinstance(rarity, dict):
            rarity_pct = rarity.get("currentPercentage")

        progression = raw.get("progression") or {}
        time_unlocked = progression.get("timeUnlocked")

        ach = AchievementData(
            platform_id=PLATFORM_XBOX,
            platform_title_id=str(title_id),
            achievement_id=str(raw.get("id", "")),
            game_name=self.game_name or "",
            achievement_name=raw.get("name", ""),
            description=raw.get("description", "") or None,
            locked_description=raw.get("lockedDescription", "") or None,
            gamerscore=gamerscore,
            rarity=rarity_pct,
            image_url=get_image_path(image_url) if image_url else None,
            unlocked=raw.get("progressState") == "Achieved",
            time_unlocked=time_unlocked,
        )
        return ach

    # -----------------------------------------------------------------
    # Public API  — AchievementAPI abstract interface
    # -----------------------------------------------------------------

    def get_user_achievements(self, user_id: str) -> list[AchievementData]:
        """Return every achievement across all of the user's titles.

        .. note::

           This issues one HTTP request per title the user owns and can
           therefore be *very* slow.  Prefer
           ``get_user_achievements_for_title`` when you already know the
           title ID.
        """
        content = xbl_get(f"/v2/titles/{user_id}")
        titles = content.get("titles", []) if isinstance(content, dict) else []

        all_achievements: list[AchievementData] = []
        for title in titles:
            tid = str(title.get("titleId", ""))
            if not tid:
                continue
            try:
                all_achievements.extend(self._build_achievements(user_id, tid))
            except AchievementAPIError:
                # Skip titles whose achievements can't be fetched.
                continue

        return all_achievements

    def get_title_achievements(self, title_id: str) -> list[AchievementData]:
        """Return every achievement defined for *title_id*.

        The OpenXBL API always requires a user context, so the default
        ``xuid`` supplied to the constructor is used here.  The returned
        achievements have ``unlocked`` set to ``False`` and
        ``time_unlocked`` cleared because they represent title-level
        definitions rather than any particular player's progress.
        """
        xuid = self._require_xuid()
        user_achievements = self._build_achievements(xuid, title_id)

        result: list[AchievementData] = []
        for a in user_achievements:
            ach = AchievementData(
                platform_id=a.platform_id,
                platform_title_id=a.platform_title_id,
                achievement_id=a.achievement_id,
                game_name=a.game_name,
                achievement_name=a.achievement_name,
                description=a.description,
                locked_description=a.locked_description,
                gamerscore=a.gamerscore,
                rarity=a.rarity,
                image_url=a.image_url,
                unlocked=False,
                time_unlocked=None,
            )
            result.append(ach)
        return result

    def get_user_achievements_for_title(
        self, user_id: str, title_id: str
    ) -> list[AchievementData]:
        """Return user achievements for *title_id* (including progress)."""
        return self._build_achievements(user_id, title_id)


class XboxProfileAPI(ProfileAPI):
    """Fetch Xbox user profiles from the OpenXBL API."""

    @staticmethod
    def get_xuid_from_gamertag(gamertag: str) -> str:
        """Return the XUID for the given gamertag."""
        gamertag = gamertag.strip()
        try:
            content = xbl_get(f"/v2/search/{_path_segment(gamertag)}")
        except AchievementAPIError as exc:
            raise ProfileAPIError(
                f"Failed to fetch Xbox profile for gamertag {gamertag}: {exc}"
            ) from exc

        people = content.get("people") if isinstance(content, dict) else None
        if not people:
            raise ProfileAPIError(f"No player named {gamertag} was found.")

        returned_profile = people[0]
        if returned_profile["gamertag"] != gamertag:
            raise ProfileAPIError(
                "Exact match not found. Make sure you entered the correct "
                "gamertag, including capitalization."
            )
        return returned_profile["xuid"]

    def get_bio(self, gamertag: str, xuid: str) -> str:
        """Return the current bio of the given player.

        The gamertag is used for the lookup, and the XUID to make sure that it
        still belongs to the same player.

        Raises :class:`ProfileAPIError` if the request fails or the
        response is not about the expected player.
        """
        try:
            content = xbl_get(
                f"/v2/friends/search?gt={_path_segment(gamertag)}", fresh=True
            )
        except AchievementAPIError as exc:
            raise ProfileAPIError(str(exc)) from exc

        try:
            profile = content["profileUsers"][0]
            settings = {s["id"]: s["value"] for s in profile["settings"]}
            found_xuid = str(profile["id"])
        except (KeyError, IndexError, TypeError) as exc:
            raise ProfileAPIError("Unexpected response from OpenXBL.") from exc

        if found_xuid != str(xuid):
            raise ProfileAPIError("The gamertag belongs to another player.")
        return settings.get("Bio") or ""

    def fetch_profile(
        self, user_id: str, fresh: bool = False
    ) -> tuple[str, str]:
        """Return the gamertag and picture URL for the given XUID.

        With ``fresh``, a cached response is not used.

        Raises :class:`ProfileAPIError` if the request fails or the
        response format is unexpected.
        """
        try:
            content = xbl_get(f"/v2/account/{user_id}", fresh=fresh)
        except AchievementAPIError as exc:
            raise ProfileAPIError(
                f"Failed to fetch Xbox profile for user {user_id}: {exc}"
            ) from exc

        try:
            settings = content["profileUsers"][0]["settings"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProfileAPIError(
                f"Unexpected response format when fetching Xbox profile "
                f"for user {user_id}."
            ) from exc

        settings_map = {s["id"]: s["value"] for s in settings}

        gamertag = settings_map.get("Gamertag")
        if not gamertag:
            raise ProfileAPIError(
                f"Gamertag not found in Xbox profile for user {user_id}."
            )

        return gamertag, settings_map.get("GameDisplayPicRaw", "")

    def get_user_profile(self, user_id: str) -> Profile:
        """Return the Xbox profile for the given XUID.

        Raises :class:`ProfileAPIError` like :meth:`fetch_profile`.
        """
        gamertag, avatar_url = self.fetch_profile(user_id)
        return Profile(
            platform_id=PLATFORM_XBOX,
            name=gamertag,
            image_url=get_image_path(avatar_url) if avatar_url else "",
        )
