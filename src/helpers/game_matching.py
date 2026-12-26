"""Combining of the entries that a game has on different platforms."""

from __future__ import annotations

from collections import defaultdict
from typing import Iterable

from ..models import db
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
    :func:`~src.helpers.game_validation.regroup_by_achievements` checks the
    match.  The matcher does not know about changes made by that function.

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
        by_hand: set[int] = set()

        rows = Title.query.with_entities(
            Title.id,
            Title.combined_into_id,
            Title.name,
            Title.platform,
            Title.matched_manually,
        ).order_by(Title.id)
        for title_id, combined_into_id, name, title_platform, manual in rows:
            game_id = combined_into_id or title_id
            platforms[game_id].add(title_platform)
            self._games[normalize_name(name)].append(game_id)
            if combined_into_id:
                self._combined.add(game_id)
            elif manual:
                by_hand.add(game_id)

        # Entries that were taken out of their game, not combined, by hand.
        self._separated: set[int] = by_hand - self._combined
        self._taken: set[int] = {
            game_id for game_id, found in platforms.items() if platform in found
        }

    def games_named(self, names: Iterable[str | None]) -> list[int]:
        """Return the IDs of the games with any of ``names``, in order.

        Entries that were taken out of their game by hand are left out, since
        nothing may be combined with them automatically.
        """
        keys = {normalize_name(name) for name in names} - _PLACEHOLDER_KEYS
        found = {game_id for key in keys for game_id in self._games[key]}
        return sorted(found - self._separated)

    def combine(self, title: Title) -> None:
        """Combine ``title`` with the same game on other platforms, if any.

        The caller is responsible for committing the session.
        """
        if (
            title.matched_manually
            or title.combined_into_id is not None
            or title.id in self._combined
        ):
            return
        for game_id in self.games_named([title.name]):
            if game_id not in self._taken:
                title.combined_into_id = game_id
                self._taken.add(game_id)
                return


def lock_game(title: Title) -> list[Title]:
    """Return the titles of a game, which others can not change anymore.

    The database is locked before the titles are read, because a sync may have
    changed the game since ``title`` was loaded.
    """
    lock_database()
    db.session.flush()
    return title.game_titles()


def uncombine_title(title: Title) -> list[Title]:
    """Take ``title`` out of its game, so that it is shown on its own again.

    The other titles of the game stay together.  ``title`` is not combined
    automatically again, even if its name was not known so far.  The caller is
    responsible for committing the session.

    :return: The titles that ``title`` was combined with.
    :raises ValueError: If the title is not combined with any other.
    """
    others = [t for t in lock_game(title) if t.id != title.id]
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
    kept, moved = lock_game(main), lock_game(other)
    if main.game_id == other.game_id:
        raise ValueError("These entries already belong to the same game.")
    for title in kept + moved:
        title.matched_manually = True
    for title in moved:
        title.combined_into_id = main.game_id
    return moved
