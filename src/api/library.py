"""Saving of game libraries, which can contain many thousands of games."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import batched

from ..helpers.game_matching import GameMatcher, is_unnamed
from ..helpers.game_validation import regroup_by_achievements
from ..helpers.manual_icons import is_manual_icon
from ..helpers.platform_data import abort_if_unlinked
from ..helpers.transactions import has_changes, save, update_row
from ..models import db
from ..models.title import Title
from ..models.user_title import UserTitle

_BATCH_SIZE = 500


@dataclass
class LibraryEntry:
    """
    A game in a user's library, as reported by the platform.

    Values that are ``None`` are unknown.  They leave existing rows unchanged.
    """

    platform_title_id: str
    name: str | None = None
    image_path: str | None = None
    media_type: str | None = None
    total_achievements: int | None = None
    current_achievements: int | None = None
    progress_percentage: int | None = None
    last_played: str = ""
    no_achievements: bool | None = None


def save_library(
    user_id: int, platform: int, account_id: str, entries: list[LibraryEntry]
) -> None:
    """
    Create or update the :class:`Title` and :class:`UserTitle` of every entry.

    Titles that are new, or had no name so far, are combined with the same
    game on other platforms.

    All existing rows are loaded before the first change.  The database is
    therefore only locked for as long as it takes to write the changes.

    :param user_id: The owner of the library.
    :param platform: The platform all entries belong to.
    :param account_id: The platform account that the library was requested for.
    :param entries: The games in the library.
    :raises AchievementAPIError: If the account was unlinked in the meantime.
    """

    def write() -> None:
        """Look up the existing rows, then create or update them."""
        titles = _load_titles(platform, entries)
        user_titles = _load_user_titles(user_id, platform)
        unmatched = _find_unmatched(titles, entries)
        matcher = None
        if unmatched:
            matcher = GameMatcher(platform)
            # The matcher has locked the database, so this stays true.
            abort_if_unlinked(user_id, platform, account_id)
            # Another sync may have matched them before the database was
            # locked.  If it added new ones, saving fails and is repeated.
            existing = [
                e for e in unmatched.values() if e.platform_title_id in titles
            ]
            titles.update(_load_titles(platform, existing))
            unmatched = _find_unmatched(titles, entries)
        for entry in entries:
            title_id = entry.platform_title_id
            if title_id not in titles:
                titles[title_id] = _new_title(platform, entry)
            else:
                # These may have been missing or wrong so far.
                image_url = entry.image_path
                if is_manual_icon(titles[title_id].image_url):
                    image_url = None
                update_row(
                    titles[title_id],
                    name=entry.name or None,
                    image_url=image_url,
                    media_type=entry.media_type or None,
                    no_achievements=entry.no_achievements,
                )
                titles[title_id].raise_total(entry.total_achievements)
            if (
                matcher
                and title_id in unmatched
                and not is_unnamed(titles[title_id].name)
            ):
                matcher.combine(titles[title_id])
                # Its achievements may have been synced before its name.
                is_new = titles[title_id].id is None
                if not is_new and regroup_by_achievements(titles[title_id]):
                    # Later entries may belong to the game that it has left.
                    matcher = GameMatcher(platform)

            if title_id not in user_titles:
                user_titles[title_id] = _new_user_title(
                    user_id, titles[title_id], entry
                )
            else:
                update_row(
                    user_titles[title_id],
                    current_achievements=entry.current_achievements,
                    progress_percentage=entry.progress_percentage,
                    last_played=entry.last_played or None,
                )
        if matcher is None and has_changes():
            abort_if_unlinked(user_id, platform, account_id)

    save(write)


def _load_titles(
    platform: int, entries: list[LibraryEntry]
) -> dict[str, Title]:
    """Return the existing titles of ``entries`` by platform title ID.

    Titles that were loaded before are updated.
    """
    titles: dict[str, Title] = {}
    for batch in batched(entries, _BATCH_SIZE):
        query = Title.query.filter(
            Title.platform == platform,
            Title.platform_title_id.in_([e.platform_title_id for e in batch]),
        ).populate_existing()
        titles.update({title.platform_title_id: title for title in query})
    return titles


def _find_unmatched(
    titles: dict[str, Title], entries: list[LibraryEntry]
) -> dict[str, LibraryEntry]:
    """Return the entries that are new, or had no name so far, by title ID."""
    return {
        entry.platform_title_id: entry
        for entry in entries
        if entry.platform_title_id not in titles
        or is_unnamed(titles[entry.platform_title_id].name)
    }


def _load_user_titles(user_id: int, platform: int) -> dict[str, UserTitle]:
    """Return the user's rows for a platform by platform title ID."""
    rows = (
        db.session.query(Title.platform_title_id, UserTitle)
        .join(UserTitle.title)
        .filter(UserTitle.user_id == user_id, Title.platform == platform)
    )
    return {title_id: user_title for title_id, user_title in rows}


def _new_title(platform: int, entry: LibraryEntry) -> Title:
    """Add a :class:`Title` for ``entry`` to the session."""
    title = Title(
        name=entry.name or "Unknown Title",
        platform=platform,
        platform_title_id=entry.platform_title_id,
        image_url=entry.image_path,
        media_type=entry.media_type or None,
        total_achievements=entry.total_achievements or 0,
        no_achievements=bool(entry.no_achievements),
    )
    db.session.add(title)
    return title


def _new_user_title(
    user_id: int, title: Title, entry: LibraryEntry
) -> UserTitle:
    """Add a :class:`UserTitle` for ``entry`` to the session."""
    user_title = UserTitle(
        user_id=user_id,
        title=title,
        current_achievements=entry.current_achievements,
        progress_percentage=entry.progress_percentage,
        last_played=entry.last_played,
    )
    db.session.add(user_title)
    return user_title
