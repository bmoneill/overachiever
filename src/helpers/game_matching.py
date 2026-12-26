"""Combining of the entries that a game has on different platforms."""

from __future__ import annotations

from collections import defaultdict

from ..models.achievement import Achievement
from ..models.title import Title
from .names import normalize_name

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

    All titles are read once, when the matcher is created.
    """

    def __init__(self, platform: int) -> None:
        """Load the games that are not on ``platform`` yet."""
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
            or title.combined_into_id is not None
            or title.id in self._combined
        ):
            return
        for game_id in self._games.get(normalize_name(title.name), []):
            if game_id not in self._taken:
                title.combined_into_id = game_id
                self._taken.add(game_id)
                return


def separate_if_different(title: Title) -> bool:
    """Undo the combining of ``title`` if its achievements are different.

    Different games can have the same name, such as "DOOM" from 1993 and from
    2016.  They are recognized by not having a single achievement name in
    common.  To be called when the achievements of ``title`` become known.

    Titles with different names were combined on purpose, using
    :func:`combine_titles`, and stay together.  The caller is responsible for
    committing the session.

    :return: Whether the title was separated from its game.
    """
    others = [t for t in title.game_titles() if t.id != title.id]
    name = normalize_name(title.name)
    if not others or all(normalize_name(t.name) != name for t in others):
        return False

    own_names = _achievement_names([title])
    other_names = _achievement_names(others)
    if not own_names or not other_names or own_names & other_names:
        return False

    uncombine_title(title)
    return True


def uncombine_title(title: Title) -> list[Title]:
    """Take ``title`` out of its game, so that it is shown on its own again.

    The other titles of the game stay together.  The caller is responsible for
    committing the session.

    :return: The titles that ``title`` was combined with.
    :raises ValueError: If the title is not combined with any other.
    """
    others = [t for t in title.game_titles() if t.id != title.id]
    if not others:
        raise ValueError("This entry is not combined with any other.")
    if title.combined_into_id is None:
        # The others need a new main title.
        others[0].combined_into_id = None
        for other in others[1:]:
            other.combined_into_id = others[0].id
    title.combined_into_id = None
    return others


def _achievement_names(titles: list[Title]) -> set[str]:
    """Return the normalized names of all achievements of ``titles``."""
    rows = Achievement.query.with_entities(Achievement.achievement_name).filter(
        Achievement.title_id.in_([title.id for title in titles])
    )
    return {normalize_name(name) for (name,) in rows} - {""}


def combine_titles(main: Title, other: Title) -> list[Title]:
    """Combine two games, including everything already combined with them.

    The caller is responsible for committing the session.

    :param main: The game whose name, cover and address are kept.
    :param other: The game that is shown as a part of ``main`` from now on.
    :return: The titles that were moved.
    :raises ValueError: If the titles already belong to the same game.
    """
    if main.game_id == other.game_id:
        raise ValueError("These entries already belong to the same game.")
    moved = other.game_titles()
    for title in moved:
        title.combined_into_id = main.game_id
    return moved
