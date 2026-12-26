"""Tests for :mod:`src.helpers.combined_achievements`."""

from __future__ import annotations

import pytest

from src.helpers.combined_achievements import (
    CombinedAchievement,
    combine_achievements,
)
from src.helpers.platform import PLATFORM_STEAM, PLATFORM_XBOX


@pytest.fixture()
def titles(make_title) -> list:
    """The same game on Xbox and Steam."""
    xbox = make_title(platform=PLATFORM_XBOX)
    steam = make_title(platform=PLATFORM_STEAM, combined_into_id=xbox.id)
    return [xbox, steam]


@pytest.fixture()
def make_pair(titles, make_achievement):
    """Return a factory for an achievement that is on both platforms."""

    def _factory(xbox: dict, steam: dict) -> CombinedAchievement:
        members = []
        for title, values in zip(titles, (xbox, steam)):
            values = dict(values)
            unlocked = "time" in values
            time = values.pop("time", None)
            member = make_achievement(title, achievement_name="A", **values)
            member.unlocked, member.time_unlocked = unlocked, time
            members.append(member)
        [combined] = combine_achievements(members)
        return combined

    return _factory


def test_grouping(titles, make_achievement) -> None:
    """Only equal names on different platforms are combined."""
    names = [
        ["Dragon Soul", "Twin", "Twin", "!!!", "Xbox only"],
        ["DRAGON-SOUL!", "Twin", "???", "Steam only"],
    ]
    achievements = [
        make_achievement(title, achievement_name=name)
        for title, title_names in zip(titles, names)
        for name in title_names
    ]

    combined = combine_achievements(achievements)

    assert [(a.name, a.platforms) for a in combined] == [
        ("Dragon Soul", ["steam", "xbox"]),
        ("Twin", ["steam", "xbox"]),
        ("Twin", ["xbox"]),
        ("!!!", ["xbox"]),
        ("Xbox only", ["xbox"]),
        ("???", ["steam"]),
        ("Steam only", ["steam"]),
    ]


def test_values_of_both_platforms(make_pair) -> None:
    """Values missing on one platform are taken from the other."""
    combined = make_pair(
        {"gamerscore": 20, "rarity": 5.0},
        {"image_url": "/icon.png", "rarity": 2.0, "description": "Win."},
    )

    assert combined.gamerscore == 20
    assert combined.image_url == "/icon.png"
    assert combined.rarities == [("xbox", 5.0), ("steam", 2.0)]
    assert combined.rarity_percentage == 2.0
    assert combined.description_when_locked == "Win."
    assert not combined.unlocked
    assert combined.locked_platforms == []


def test_unlocked_on_one_platform(make_pair) -> None:
    """It counts as unlocked, and links lead to that platform."""
    combined = make_pair({}, {"time": "2025-01-01", "description": "Win."})

    assert combined.unlocked
    assert combined.locked_platforms == ["xbox"]
    assert combined.source is combined.members[1]
    assert combined.description == "Win."


@pytest.mark.parametrize(
    ("xbox", "steam", "expected"),
    [
        ("2025-02-01", "2025-01-01", "2025-01-01"),
        ("0001-01-01", "2025-01-01", "2025-01-01"),
        (None, "2025-01-01", "2025-01-01"),
        ("0001-01-01", None, "0001-01-01"),
        (None, None, None),
    ],
)
def test_time_unlocked(make_pair, xbox, steam, expected) -> None:
    """The first real date is used."""
    assert make_pair({"time": xbox}, {"time": steam}).time_unlocked == expected


def test_secret_is_not_given_away(make_pair) -> None:
    """A description that Steam hides is not shown because Xbox has it."""
    combined = make_pair(
        {"description": "The butler did it."},
        {"locked_description": "Hidden achievement."},
    )

    assert combined.description_when_locked == "Hidden achievement."
