"""Combining of the achievements that a game has on different platforms."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Iterable

from ..models.achievement import Achievement
from ..models.title import Title
from .combined_games import platform_slugs
from .manual_icons import preferred_icon
from .names import normalize_name
from .platform import SECRET_WHEN_LOCKED
from .time_format import EARLIEST_REAL_UNLOCK


@dataclass
class CombinedAchievement:
    """An achievement together with its counterparts on other platforms.

    Offers the same attributes as :class:`~src.models.achievement.Achievement`
    to templates.  Whether members are unlocked is only known if they were
    returned by :func:`~src.api.sync.load_title_achievements`.

    Attributes:
        members: The achievement on each platform.  Never empty.
        guide_count: The number of guides for any member.
        pinned: Whether the current user pinned any member.
    """

    members: list[Achievement]
    guide_count: int = 0
    pinned: bool = False

    @property
    def ids(self) -> set[int]:
        """Primary keys of all members."""
        return {member.id for member in self.members}

    @property
    def _unlocked_members(self) -> list[Achievement]:
        """The members that the player has unlocked."""
        return [m for m in self.members if getattr(m, "unlocked", False)]

    @property
    def unlocked(self) -> bool:
        """Whether the player has unlocked this on any platform."""
        return bool(self._unlocked_members)

    @property
    def source(self) -> Achievement:
        """The member to link to: an unlocked one if possible."""
        return (self._unlocked_members or self.members)[0]

    @property
    def platforms(self) -> list[str]:
        """Names of the platforms that have this achievement."""
        return platform_slugs(m.platform_id for m in self.members)

    @property
    def locked_platforms(self) -> list[str]:
        """Platforms the player still has to unlock this on.

        Empty if it is not unlocked anywhere.
        """
        if not self.unlocked:
            return []
        done = platform_slugs(m.platform_id for m in self._unlocked_members)
        return [slug for slug in self.platforms if slug not in done]

    @property
    def time_unlocked(self) -> str | None:
        """When the player first unlocked this, if known."""
        times = [m.time_unlocked for m in self._unlocked_members]
        known = [time for time in times if time]
        real = [time for time in known if time > EARLIEST_REAL_UNLOCK]
        return min(real or known, default=None)

    @property
    def name(self) -> str:
        """The name of the achievement."""
        return self.members[0].achievement_name

    @property
    def description(self) -> str | None:
        """Description to show a player who has unlocked this."""
        candidates = self._unlocked_members or self.members
        return next((m.description for m in candidates if m.description), None)

    @property
    def description_when_locked(self) -> str | None:
        """Description to show a player who has not unlocked this.

        If it is a secret on one platform, the others do not give it away.
        """
        for member in self.members:
            if (
                member.platform_id in SECRET_WHEN_LOCKED
                and member.locked_description
            ):
                return member.locked_description
        texts = (m.description_when_locked for m in self.members)
        return next(filter(None, texts), None)

    @property
    def gamerscore(self) -> int | None:
        """The Gamerscore, which only Xbox achievements have."""
        scores = (m.gamerscore for m in self.members)
        return next((s for s in scores if s is not None), None)

    @property
    def image_url(self) -> str | None:
        """The icon of any platform."""
        return preferred_icon(m.image_url for m in self.members)

    @property
    def rarities(self) -> list[tuple[str, float]]:
        """The platforms with a known rarity, and that rarity."""
        return [
            (m.platform, m.rarity) for m in self.members if m.rarity is not None
        ]

    @property
    def rarity_percentage(self) -> float | None:
        """The lowest rarity on any platform, used for sorting."""
        return min((rarity for _, rarity in self.rarities), default=None)


def group_by_name(achievements: Iterable[Any]) -> list[list[Any]]:
    """Group the achievements of one game that have the same name.

    Achievements of the same title are always kept apart, because platforms
    allow different achievements to share a name.

    :param achievements: Objects or rows with the attributes ``title_id`` and
        ``achievement_name``.
    """
    groups: list[list[Any]] = []
    groups_by_key: dict[str, list[list[Any]]] = defaultdict(list)
    for achievement in achievements:
        key = normalize_name(achievement.achievement_name)
        for group in groups_by_key[key] if key else []:
            if all(m.title_id != achievement.title_id for m in group):
                group.append(achievement)
                break
        else:
            group = [achievement]
            groups.append(group)
            groups_by_key[key].append(group)
    return groups


def combine_achievements(
    achievements: Iterable[Achievement],
) -> list[CombinedAchievement]:
    """Combine the achievements of one game across its platforms."""
    return [CombinedAchievement(group) for group in group_by_name(achievements)]


def load_achievements(titles: list[Title]) -> list[Achievement]:
    """Return the achievements of all entries of a game."""
    return (
        Achievement.query.filter(
            Achievement.title_id.in_([title.id for title in titles])
        )
        .order_by(Achievement.id)
        .all()
    )


def find_combined(
    achievement: Achievement, titles: list[Title]
) -> CombinedAchievement:
    """Return ``achievement`` with its counterparts in ``titles``."""
    return next(
        combined
        for combined in combine_achievements(load_achievements(titles))
        if achievement.id in combined.ids
    )
