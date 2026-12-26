"""Combining of the entries that a game has on different platforms."""

from __future__ import annotations

from collections import defaultdict

from ..models import db
from ..models.achievement import Achievement
from ..models.title import Title
from .names import normalize_name
from .transactions import lock_database

# Stored when a platform does not name a game.
_PLACEHOLDER_KEYS: set[str] = {"", "unknown", "unknowntitle"}


def is_unnamed(name: str | None) -> bool:
    """Return whether ``name`` says nothing about which game it belongs to."""
    return normalize_name(name) in _PLACEHOLDER_KEYS


class GameMatcher:
    """Finds the games that new titles of one platform belong to.

    Games are the same if their names are equal according to
    :func:`~src.helpers.names.normalize_name`.  Games that already have an
    entry on the platform are not matched, since two entries of one platform
    are different games or editions.

    The achievements of a new title are not known yet.  Once they are,
    :func:`separate_if_different` checks the match.

    All titles are read once, when the matcher is created.  The database is
    locked from then on until the session is committed.  Otherwise, two syncs
    at the same time could add different editions to the same game.
    """

    def __init__(self, platform: int) -> None:
        """Load the games that are not on ``platform`` yet."""
        lock_database()
        platforms: dict[int, set[int]] = defaultdict(set)
        self._games: dict[str, list[int]] = defaultdict(list)
        self._combined: set[int] = set()

        rows = Title.query.with_entities(
            Title.id, Title.combined_into_id, Title.name, Title.platform
        ).order_by(Title.id)
        for title_id, combined_into_id, name, title_platform in rows:
            game_id = combined_into_id or title_id
            platforms[game_id].add(title_platform)
            self._games[normalize_name(name)].append(game_id)
            if combined_into_id:
                self._combined.add(game_id)

        self._taken: set[int] = {
            game_id for game_id, found in platforms.items() if platform in found
        }

    def combine(self, title: Title) -> None:
        """Combine ``title`` with the same game on other platforms, if any.

        The caller is responsible for committing the session.
        """
        if (
            is_unnamed(title.name)
            or title.matched_manually
            or title.combined_into_id is not None
            or title.id in self._combined
        ):
            return
        for game_id in self._games.get(normalize_name(title.name), []):
            if game_id not in self._taken:
                title.combined_into_id = game_id
                self._taken.add(game_id)
                return


def _lock_game(title: Title) -> list[Title]:
    """Return the titles of a game, which others can not change anymore.

    The database is locked first and the titles are read again, because a sync
    may have changed the game since ``title`` was loaded.
    """
    lock_database()
    db.session.flush()
    db.session.refresh(title)
    titles = title.game_titles()
    for other in titles:
        db.session.refresh(other)
    return titles


def separate_if_different(title: Title) -> None:
    """Split the game of ``title`` if it consists of different games.

    Different games can have the same name, such as "DOOM" from 1993 and from
    2016.  They are recognized by not having a single achievement name in
    common.  To be called when the achievements of ``title`` become known.

    Nothing happens until the achievements of all entries are known.  Splitting
    earlier could separate an entry from a counterpart that is synced later.
    Entries that were combined by :func:`combine_titles` stay together.  The
    caller is responsible for committing the session.
    """
    titles = _lock_game(title)
    names = _achievement_names(titles)
    if len(titles) < 2 or not all(names[t.id] for t in titles):
        return

    # Every group is a list of titles, and all achievement names they have.
    groups: list[tuple[list[Title], set[str]]] = []
    by_hand = [t for t in titles if t.matched_manually]
    for members in [by_hand, *([t] for t in titles if t not in by_hand)]:
        found = set().union(*(names[t.id] for t in members))
        for group in [g for g in groups if g[1] & found]:
            groups.remove(group)
            members = group[0] + members
            found |= group[1]
        if members:
            groups.append((members, found))

    for members, _ in groups:
        # The main title of the game, if it is in this group, stays the same.
        members.sort(key=lambda t: (t.combined_into_id is not None, t.id))
        members[0].combined_into_id = None
        for other in members[1:]:
            other.combined_into_id = members[0].id


def _achievement_names(titles: list[Title]) -> dict[int, set[str]]:
    """Return the normalized achievement names of each title by its ID."""
    names: dict[int, set[str]] = {title.id: set() for title in titles}
    rows = Achievement.query.with_entities(
        Achievement.title_id, Achievement.achievement_name
    ).filter(Achievement.title_id.in_(names))
    for title_id, name in rows:
        names[title_id].add(normalize_name(name))
    return {title_id: found - {""} for title_id, found in names.items()}


def uncombine_title(title: Title) -> list[Title]:
    """Take ``title`` out of its game, so that it is shown on its own again.

    The other titles of the game stay together.  ``title`` is not combined
    automatically again, even if its name was not known so far.  The caller is
    responsible for committing the session.

    :return: The titles that ``title`` was combined with.
    :raises ValueError: If the title is not combined with any other.
    """
    others = [t for t in _lock_game(title) if t.id != title.id]
    if not others:
        raise ValueError("This entry is not combined with any other.")
    if title.combined_into_id is None:
        # The others need a new main title.
        others[0].combined_into_id = None
        for other in others[1:]:
            other.combined_into_id = others[0].id
    title.combined_into_id = None
    title.matched_manually = True
    return others


def combine_titles(main: Title, other: Title) -> list[Title]:
    """Combine two games, including everything already combined with them.

    They stay together even if their achievements are different.

    The caller is responsible for committing the session.

    :param main: The game whose name, cover and address are kept.
    :param other: The game that is shown as a part of ``main`` from now on.
    :return: The titles that were moved.
    :raises ValueError: If the titles already belong to the same game.
    """
    kept, moved = _lock_game(main), _lock_game(other)
    if main.game_id == other.game_id:
        raise ValueError("These entries already belong to the same game.")
    for title in kept + moved:
        title.matched_manually = True
    for title in moved:
        title.combined_into_id = main.game_id
    return moved
