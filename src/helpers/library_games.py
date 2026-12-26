"""Combining of the games in a player's library."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from ..models.user_title import UserTitle
from .manual_icons import preferred_icon


@dataclass
class LibraryGame:
    """A game in a player's library, on every platform they have it on.

    Attributes:
        entries: The player's progress on each platform.  Never empty.
    """

    entries: list[UserTitle]

    @property
    def main(self) -> UserTitle:
        """The entry in which the player got furthest."""
        return max(self.entries, key=_progress)

    @property
    def name(self) -> str:
        """The name of the game."""
        return self.entries[0].name

    @property
    def image_url(self) -> str | None:
        """The cover of any platform."""
        return preferred_icon(e.image_url for e in self.entries)

    @property
    def platforms(self) -> list[str]:
        """Names of the platforms the player has this game on."""
        return sorted({entry.platform for entry in self.entries})

    @property
    def last_played(self) -> str:
        """When the player last played this on any platform."""
        return max(entry.last_played or "" for entry in self.entries)

    @property
    def has_achievements(self) -> bool:
        """Whether this may have achievements.

        Steam libraries contain many games that do not have any.
        """
        return any(
            entry.platform != "steam" or entry.total_achievements != 0
            for entry in self.entries
        )


def _progress(entry: UserTitle) -> tuple[float, int]:
    """Return the share and number of achievements unlocked in an entry."""
    current = entry.current_achievements or 0
    total = entry.total_achievements or 0
    return (current / total if total else 0, current)


def combine_library(user_titles: list[UserTitle]) -> list[LibraryGame]:
    """Combine the entries of a player that belong to the same game."""
    games: dict[int, list[UserTitle]] = defaultdict(list)
    for user_title in user_titles:
        games[user_title.title.game_id].append(user_title)
    return [LibraryGame(entries) for entries in games.values()]
