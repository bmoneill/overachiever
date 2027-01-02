"""Synchronization layer between external platform APIs and the local database.

This module provides high-level functions that routes call to:

1. **Sync** — fetch data from external platform APIs and upsert it into
   the local database (Titles, UserTitles, Achievements, UserAchievements).
2. **Load** — query the local database and return model instances ready
   for template rendering.

Routes should never touch raw API response dicts directly.  Instead they
call the ``sync_*`` helpers (wrapped in a ``try``/``except`` for
:class:`AchievementAPIError`) and then call the ``load_*`` helpers to
retrieve persisted data.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from threading import Lock
from typing import Any

from flask import url_for
from sqlalchemy.orm.attributes import set_committed_value

from ..helpers.account_deletion import abort_if_deleted
from ..helpers.game_matching import GameMatcher
from ..helpers.game_validation import regroup_by_achievements
from ..helpers.image_cache import try_get_image_path
from ..helpers.manual_icons import is_manual_icon
from ..helpers.names import normalize_name
from ..helpers.platform import (
    PLATFORM_PSN,
    PLATFORM_STEAM,
    PLATFORM_XBOX,
    X360_MEDIA_TYPES,
)
from ..helpers.platform_data import abort_if_unlinked, count_achievements
from ..helpers.removed_achievements import flag_removed
from ..helpers.time_format import known_unlock_time
from ..helpers.transactions import has_changes, save, update_row
from ..models import db
from ..models.achievement import Achievement
from ..models.title import Title
from ..models.user import User
from ..models.user_achievement import UserAchievement
from ..models.xbox360icon import Xbox360Icon
from .achievement_api import AchievementAPIError, AchievementData
from .library import LibraryEntry, save_library
from .psn import PSNAchievementAPI, fetch_trophy_titles
from .steam import SteamAchievementAPI, steam_get
from .xbox import XboxAchievementAPI, xbl_get

ICON_LOOKUP_EXPIRY = 10 * 60  # 10 minutes

_icon_lookup: dict[str, Any] = {}
_icon_lookup_lock = Lock()


# ---------------------------------------------------------------------------
# Internal upsert helpers
# ---------------------------------------------------------------------------


def _upsert_title(
    platform: int,
    platform_title_id: str,
    name: str,
    image_url: str | None = None,
    media_type: str | None = None,
    total_achievements: int = 0,
) -> Title:
    """Find or create a :class:`Title` row.

    Returns the (possibly new) ``Title`` instance.  The caller is
    responsible for committing the session.
    """
    db_title: Title | None = Title.query.filter_by(
        platform=platform,
        platform_title_id=str(platform_title_id),
    ).first()

    if db_title is None:
        db_title = Title(
            name=name,
            platform=platform,
            platform_title_id=str(platform_title_id),
            image_url=try_get_image_path(image_url),
            media_type=media_type or None,
            total_achievements=total_achievements,
        )
        GameMatcher(platform).combine(db_title)
        db.session.add(db_title)
        db.session.flush()
    elif db_title.image_url is None:
        # The cover could not be downloaded before, or was not known.
        db_title.image_url = try_get_image_path(image_url)

    return db_title


def _sync_achievements(
    db_title: Title,
    achievements: list[AchievementData],
    user_id: int,
    is_x360: bool = False,
    complete: bool = False,
) -> None:
    """Upsert the achievements of a title and which of them a user unlocked.

    All existing rows are loaded at once, since there can be thousands.  The
    caller is responsible for committing the session.

    With ``complete``, saved achievements that are not in ``achievements`` are
    flagged as removed.
    """
    existing: dict[str, Achievement] = {
        db_ach.achievement_id: db_ach for db_ach in db_title.achievements
    }
    unlocks: dict[int, UserAchievement] = _load_unlocks(user_id, db_title)
    icons: dict[str, str] = _load_x360_icons(db_title) if is_x360 else {}

    # Repeated achievements would otherwise be created twice.
    unique = {str(ach.achievement_id): ach for ach in achievements}
    for achievement_id, ach in unique.items():
        image_url = icons.get(achievement_id) or ach.image_url or None

        db_ach = existing.get(achievement_id)
        if db_ach is None:
            db_ach = Achievement(
                achievement_id=achievement_id,
                title_id=db_title.id,
                achievement_name=ach.achievement_name,
                description=ach.description or None,
                locked_description=ach.locked_description or None,
                gamerscore=ach.gamerscore,
                rarity=ach.rarity,
                image_url=image_url,
            )
            db.session.add(db_ach)
            existing[achievement_id] = db_ach
        else:
            update_row(
                db_ach,
                achievement_name=ach.achievement_name or None,
                description=ach.description or None,
                locked_description=ach.locked_description or None,
                gamerscore=ach.gamerscore,
                rarity=ach.rarity,
                image_url=(
                    None if is_manual_icon(db_ach.image_url) else image_url
                ),
            )

        user_ach = unlocks.get(db_ach.id)
        time_unlocked = known_unlock_time(getattr(ach, "time_unlocked", None))
        if not getattr(ach, "unlocked", False):
            # Xbox 360 unlocks are never taken back, and a player part that
            # came back empty would otherwise remove all of them.
            if user_ach is not None and not is_x360:
                db.session.delete(user_ach)
        elif user_ach is None:
            db.session.add(
                UserAchievement(
                    user_id=user_id,
                    achievement=db_ach,
                    time_unlocked=time_unlocked,
                )
            )
        else:
            update_row(user_ach, time_unlocked=time_unlocked)

    if complete:
        flag_removed(existing.values(), set(unique))


def _load_unlocks(user_id: int, db_title: Title) -> dict[int, UserAchievement]:
    """Return what a user unlocked in a title, by ``Achievement.id``."""
    rows = UserAchievement.query.join(UserAchievement.achievement).filter(
        UserAchievement.user_id == user_id,
        Achievement.title_id == db_title.id,
    )
    return {row.achievement_id: row for row in rows}


def _load_x360_icons(db_title: Title) -> dict[str, str]:
    """Return the addresses of manually added icons by achievement ID."""
    if not db_title.platform_title_id.isdecimal():
        return {}
    icons = Xbox360Icon.query.filter_by(
        title_id=int(db_title.platform_title_id)
    )
    return {
        str(icon.achievement_id): url_for("static", filename=icon.url)
        for icon in icons
    }


# ---------------------------------------------------------------------------
# Steam achievement-count batch helper (moved from routes)
# ---------------------------------------------------------------------------


def _fetch_steam_achievement_counts(
    steam_id: str,
    appids: list[str],
    errors: list[AchievementAPIError] | None = None,
) -> dict[str, tuple[int, int]]:
    """Batch-fetch achievement counts for Steam games.

    Calls ``GetTopAchievementsForGames`` in batches and returns a dict
    mapping *appid* -> ``(unlocked, total)``.  The games of a batch that
    fails are left out, and its error is added to *errors*.
    """
    counts: dict[str, tuple[int, int]] = {}
    batch_size = 100
    for start in range(0, len(appids), batch_size):
        batch = appids[start : start + batch_size]
        params: dict[str, str] = {
            "steamid": steam_id,
            "max_achievements": "10000",
        }
        for i, appid in enumerate(batch):
            params[f"appids[{i}]"] = appid
        try:
            data = steam_get(
                "/IPlayerService/GetTopAchievementsForGames/v1",
                params=params,
            )
            for game in data.get("games", []):
                aid = str(game.get("appid", ""))
                total = game.get("total_achievements", 0)
                unlocked = len(game.get("achievements", []))
                counts[aid] = (unlocked, total)
        except AchievementAPIError as exc:
            if errors is not None:
                errors.append(exc)
    return counts


# ---------------------------------------------------------------------------
# Per-platform game-list sync
# ---------------------------------------------------------------------------


def _xbox_has_no_achievements(ach_info: dict) -> bool | None:
    """Return whether an Xbox game has no achievements, or ``None``.

    ``totalAchievements`` is 0 for most games, including ones that have
    achievements.  The total gamerscore is only 0 for games without any.

    Args:
        ach_info: The ``achievement`` object of a title in the game list.
    """
    gamerscore = ach_info.get("totalGamerscore")
    if gamerscore is None:
        return None
    return not (
        gamerscore
        or ach_info.get("totalAchievements")
        or ach_info.get("currentAchievements")
    )


def _sync_xbox_games(user: User) -> None:
    """Fetch Xbox game titles for *user* and upsert Title + UserTitle rows."""
    xuid = user.xuid
    if not xuid:
        return

    content = xbl_get(f"/v2/titles/{xuid}")
    titles = content.get("titles", []) if isinstance(content, dict) else []

    entries: list[LibraryEntry] = []
    for title in titles:
        ach_info = title.get("achievement") or {}
        hist = title.get("titleHistory") or {}

        platform_title_id = str(title.get("titleId", ""))
        if not platform_title_id:
            continue

        image_url = title.get("displayImage", "")
        entries.append(
            LibraryEntry(
                platform_title_id=platform_title_id,
                name=title.get("name"),
                image_path=try_get_image_path(image_url),
                media_type=title.get("mediaItemType", ""),
                total_achievements=ach_info.get("totalAchievements"),
                current_achievements=ach_info.get("currentAchievements", 0),
                progress_percentage=ach_info.get("progressPercentage", 0),
                last_played=hist.get("lastTimePlayed", ""),
                no_achievements=_xbox_has_no_achievements(ach_info),
            )
        )

    save_library(user.id, PLATFORM_XBOX, xuid, entries)


def _sync_steam_games(user: User) -> None:
    """Fetch Steam game titles for *user* and upsert Title + UserTitle rows."""
    steam_id = user.steam_id
    if not steam_id:
        return

    data = steam_get(
        "/IPlayerService/GetOwnedGames/v1",
        params={
            "steamid": steam_id,
            "include_played_free_games": "1",
            "include_appinfo": "1",
        },
    )
    steam_games = data.get("games", [])

    appids = [str(g["appid"]) for g in steam_games if g.get("appid")]
    count_errors: list[AchievementAPIError] = []
    ach_counts = _fetch_steam_achievement_counts(steam_id, appids, count_errors)

    entries: list[LibraryEntry] = []
    for game in steam_games:
        appid = str(game.get("appid", ""))
        if not appid:
            continue

        rtime = game.get("rtime_last_played", 0)
        last_played: str = ""
        if rtime:
            last_played = datetime.fromtimestamp(
                rtime, tz=timezone.utc
            ).isoformat()

        current: int | None = None
        total: int | None = None
        progress: int | None = None
        if appid in ach_counts:
            current, total = ach_counts[appid]
            progress = round(current / total * 100) if total > 0 else 0

        entries.append(
            LibraryEntry(
                platform_title_id=appid,
                name=game.get("name"),
                image_path=try_get_image_path(
                    "https://cdn.cloudflare.steamstatic.com/steam/apps/"
                    f"{appid}/header.jpg"
                ),
                total_achievements=total,
                current_achievements=current,
                progress_percentage=progress,
                last_played=last_played,
            )
        )

    save_library(user.id, PLATFORM_STEAM, steam_id, entries)

    # Reported after saving the rest.  New games without a count are not
    # shown, which would otherwise look like a privacy setting of the player.
    if count_errors:
        raise AchievementAPIError(
            "Achievement counts could not be loaded, so some games may be "
            f"missing. {count_errors[0]}"
        )


def _sync_psn_games(user: User) -> None:
    """Fetch PSN trophy titles for *user* and upsert Title + UserTitle rows.

    The title's trophy service name is kept in ``media_type`` because it is
    needed to request the title's trophies.  PSN does not report when a game
    was last played, so the date of the latest trophy is used instead.
    """
    psn_id = user.psn_id
    if not psn_id:
        return

    entries: list[LibraryEntry] = []
    for title in fetch_trophy_titles(psn_id):
        if not title.np_communication_id:
            continue

        defined = title.defined_trophies
        earned = title.earned_trophies

        entries.append(
            LibraryEntry(
                platform_title_id=title.np_communication_id,
                name=title.title_name,
                image_path=try_get_image_path(title.title_icon_url),
                media_type=title.np_service_name,
                total_achievements=(
                    defined.bronze
                    + defined.silver
                    + defined.gold
                    + defined.platinum
                ),
                current_achievements=(
                    earned.bronze
                    + earned.silver
                    + earned.gold
                    + earned.platinum
                ),
                progress_percentage=title.progress,
                last_played=(
                    title.last_updated_datetime.isoformat()
                    if title.last_updated_datetime
                    else ""
                ),
            )
        )

    save_library(user.id, PLATFORM_PSN, psn_id, entries)


# ---------------------------------------------------------------------------
# Public sync API
# ---------------------------------------------------------------------------


def sync_user_games(user: User) -> list[str]:
    """Sync game titles for all linked platforms.

    Fetches Xbox, Steam and/or PSN game lists and upserts :class:`Title` and
    :class:`UserTitle` rows.  Also updates the user's aggregate
    ``achievement_count``.

    Returns a list of human-readable error strings (one per failed
    platform).  An empty list means everything succeeded.
    """
    errors: list[str] = []

    if user.xuid:
        try:
            _sync_xbox_games(user)
        except AchievementAPIError as exc:
            errors.append(f"Xbox: {exc}")

    if user.steam_id:
        try:
            _sync_steam_games(user)
        except AchievementAPIError as exc:
            errors.append(f"Steam: {exc}")

    if user.psn_id:
        try:
            _sync_psn_games(user)
        except AchievementAPIError as exc:
            errors.append(f"PSN: {exc}")

    _update_achievement_count(user.id)
    return errors


def _update_achievement_count(user_id: int) -> None:
    """Save the number of achievements of a user if it has changed."""
    user = User.query.filter_by(id=user_id)
    # This is None if the user was deleted.
    saved = user.with_entities(User.achievement_count).scalar()
    if saved != count_achievements(user_id):
        abort_if_deleted(user_id)
        # Counted again now that the database is locked, since another sync may
        # have saved newer progress in the meantime.
        user.update({"achievement_count": count_achievements(user_id)})
    db.session.commit()


def sync_title_achievements(
    user: User,
    platform_id: int,
    platform_title_id: str,
) -> None:
    """Fetch achievements for a single title and sync them to the database.

    Calls the appropriate platform API, then upserts :class:`Title`,
    :class:`Achievement`, and :class:`UserAchievement` rows.

    Raises :class:`AchievementAPIError` if the API call fails so that the
    caller can flash an appropriate message and fall back to cached data.
    """
    # The media type decides how the response is interpreted.  With the wrong
    # one, unlocked achievements would look locked and be removed below.
    existing = Title.find_by_platform(platform_id, platform_title_id)
    media_type: str = (existing.media_type or "") if existing else ""

    # Fetch achievements from the platform API.
    achievements: list[AchievementData]
    account_id: str | None
    if platform_id == PLATFORM_XBOX:
        account_id = user.xuid
        if not account_id:
            raise AchievementAPIError("This user has no linked Xbox account.")
        api = XboxAchievementAPI(xuid=account_id, media_type=media_type)
        achievements = api.get_user_achievements_for_title(
            account_id, platform_title_id
        )
    elif platform_id == PLATFORM_STEAM:
        account_id = user.steam_id
        if not account_id:
            raise AchievementAPIError("This user has no linked Steam account.")
        api = SteamAchievementAPI(steam_id=account_id)
        achievements = api.get_user_achievements_for_title(
            account_id, platform_title_id
        )
    elif platform_id == PLATFORM_PSN:
        account_id = user.psn_id
        if not account_id:
            raise AchievementAPIError("This user has no linked PSN account.")
        # Trophies carry no game name, and the service name must be right, so
        # both come from the title saved by the game-list sync.
        psn_title = Title.find_by_platform(platform_id, platform_title_id)
        if psn_title is None:
            raise AchievementAPIError("This game has not been synced yet.")
        media_type = psn_title.media_type or ""
        api = PSNAchievementAPI(service_name=media_type)
        achievements = api.get_user_achievements_for_title(
            account_id, platform_title_id
        )
    else:
        raise AchievementAPIError(f"Unsupported platform: {platform_id}")

    if not achievements:
        return

    # Derive game name from the API response.
    game_name: str = ""
    for ach in achievements:
        if ach.game_name:
            game_name = ach.game_name
            break

    user_id = user.id
    total = len({ach.achievement_id for ach in achievements})

    def write() -> None:
        """Create or update the title and its achievements."""
        db_title = _upsert_title(
            platform=platform_id,
            platform_title_id=platform_title_id,
            name=game_name or "Unknown",
            media_type=media_type or None,
            total_achievements=total,
        )

        is_x360 = (
            platform_id == PLATFORM_XBOX and media_type in X360_MEDIA_TYPES
        )

        is_first_sync = db_title.achievements.first() is None
        _sync_achievements(
            db_title, achievements, user_id, is_x360, api.complete_list
        )
        if api.complete_list:
            db_title.set_total(total)
        else:
            db_title.raise_total(total)
        if has_changes():
            abort_if_unlinked(user_id, platform_id, account_id)
        if is_first_sync:
            regroup_by_achievements(db_title)

    save(write)


# ---------------------------------------------------------------------------
# DB loading helpers
# ---------------------------------------------------------------------------


def load_title_achievements(
    user_id: int,
    platform_id: int,
    platform_title_id: str,
) -> tuple[list[Achievement], list[Achievement]]:
    """Load achievements from the database for one title.

    Returns ``(unlocked, locked)`` — two lists of :class:`Achievement`
    model instances.  Each instance has ad-hoc ``unlocked`` and
    ``time_unlocked`` attributes set so that templates can render them
    identically regardless of whether the data came from a fresh sync or
    an offline cache.

    Xbox achievements that are missing an icon will have the Steam
    icon-fallback logic applied automatically.
    """
    db_title = Title.find_by_platform(platform_id, platform_title_id)
    if db_title is None:
        return [], []
    unlocks = _load_unlocks(user_id, db_title)

    unlocked: list[Achievement] = []
    locked: list[Achievement] = []

    for db_ach in db_title.achievements:
        user_ach = unlocks.get(db_ach.id)
        is_unlocked = user_ach is not None
        if db_ach.removed and not is_unlocked:
            continue
        db_ach.unlocked = is_unlocked  # type: ignore[attr-defined]
        db_ach.time_unlocked = (  # type: ignore[attr-defined]
            user_ach.time_unlocked if user_ach else None
        )

        if is_unlocked:
            unlocked.append(db_ach)
        else:
            locked.append(db_ach)

    # Apply Steam icon fallbacks for Xbox achievements missing images.
    if platform_id == PLATFORM_XBOX:
        resolve_xbox_icon_fallbacks(unlocked + locked)

    return unlocked, locked


# ---------------------------------------------------------------------------
# Xbox icon-fallback utilities  (moved from routes/_helpers.py)
# ---------------------------------------------------------------------------


def _build_steam_icon_lookup() -> dict[str, str]:
    """Return a dict mapping normalized achievement name -> Steam image URL.

    Only Steam achievements that have a non-empty ``image_url`` are
    included.  When multiple Steam achievements share the same normalized
    name, the first one encountered wins (arbitrary but deterministic
    since the query is ordered by id).
    """
    steam_achievements = (
        Achievement.query.with_entities(
            Achievement.achievement_name, Achievement.image_url
        )
        .join(Title)
        .filter(Title.platform == PLATFORM_STEAM)
        .filter(Achievement.image_url.isnot(None))
        .filter(Achievement.image_url != "")
        .order_by(Achievement.id)
        .all()
    )

    lookup: dict[str, str] = {}
    for name, image_url in steam_achievements:
        key = normalize_name(name)
        if key and key not in lookup:
            lookup[key] = image_url
    return lookup


def _get_steam_icon_lookup() -> dict[str, str]:
    """Return the result of :func:`_build_steam_icon_lookup`, cached.

    Building it reads every Steam achievement in the database.  That is too
    much work for each view of a page, most of which are public.
    """
    with _icon_lookup_lock:
        built = _icon_lookup.get("built")
        if built is None or time.monotonic() - built > ICON_LOOKUP_EXPIRY:
            _icon_lookup["icons"] = _build_steam_icon_lookup()
            _icon_lookup["built"] = time.monotonic()
        return _icon_lookup["icons"]


def resolve_xbox_icon_fallbacks(achievements: list) -> None:
    """Fill in missing Xbox achievement icons using Steam equivalents.

    Accepts a list of objects that each have ``platform_id`` and
    ``image_url`` attributes, plus either ``achievement_name`` (DB model)
    or ``name`` (API dataclass).

    Achievements that already have an ``image_url`` or that are not Xbox
    achievements are left untouched.

    The icons are only meant for display.  They are not saved to the database,
    so that viewing a page does not have to wait for others to finish writing.
    """
    needs_icon = [
        a
        for a in achievements
        if getattr(a, "platform_id", None) == PLATFORM_XBOX
        and not getattr(a, "image_url", None)
    ]
    if not needs_icon:
        return

    lookup = _get_steam_icon_lookup()

    for a in needs_icon:
        raw_name = getattr(a, "achievement_name", None) or getattr(
            a, "name", ""
        )
        key = normalize_name(raw_name)
        if not key or key not in lookup:
            continue
        if isinstance(a, db.Model):
            set_committed_value(a, "image_url", lookup[key])
        else:
            a.image_url = lookup[key]
