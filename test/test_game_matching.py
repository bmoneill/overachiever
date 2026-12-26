"""Tests for :mod:`src.helpers.game_matching`."""

from __future__ import annotations

from itertools import permutations
from typing import Callable
from unittest.mock import MagicMock, patch

import pytest

from src.api.achievement_api import AchievementData
from src.api.library import LibraryEntry, save_library
from src.api.sync import _upsert_title, sync_title_achievements
from src.helpers.game_matching import combine_titles
from src.helpers.platform import PLATFORM_PSN, PLATFORM_STEAM, PLATFORM_XBOX
from src.models.title import Title

SKYRIM = "The Elder Scrolls V: Skyrim Special Edition"


def _sync(user, platform: int, *names: str | None) -> list[Title]:
    """Save a library with games of the given names, and return its titles."""
    entries = [LibraryEntry(str(i), name) for i, name in enumerate(names)]
    save_library(user.id, platform, entries)
    return (
        Title.query.filter_by(platform=platform)
        .order_by(Title.platform_title_id)
        .all()
    )


class TestNewTitles:
    """Tests for the combining of titles when a library is saved."""

    def test_names_written_differently(self, make_user) -> None:
        """Case, spaces and symbols do not matter, on any platform."""
        user = make_user()
        [xbox] = _sync(user, PLATFORM_XBOX, SKYRIM)
        [steam] = _sync(
            user, PLATFORM_STEAM, "THE ELDER SCROLLS V  Skyrim® Special-Edition"
        )
        [psn] = _sync(user, PLATFORM_PSN, SKYRIM + "™")

        assert steam.game_id == psn.game_id == xbox.id
        assert xbox.game_titles() == [xbox, steam, psn]

    def test_different_games(self, make_user) -> None:
        """Names have to be equal, not just similar."""
        user = make_user()
        [xbox] = _sync(user, PLATFORM_XBOX, SKYRIM)
        [steam] = _sync(user, PLATFORM_STEAM, "The Elder Scrolls V: Skyrim")

        assert steam.game_id != xbox.game_id

    def test_same_platform(self, make_user) -> None:
        """Each entry of a platform is matched with a different game."""
        user = make_user()
        first, second = _sync(user, PLATFORM_PSN, "Doom", "DOOM")
        assert first.game_id != second.game_id

        steam = _sync(user, PLATFORM_STEAM, "Doom", "Doom", "Doom")
        assert [title.game_id for title in steam] == [
            first.id,
            second.id,
            steam[2].id,
        ]

    @pytest.mark.parametrize("name", [None, "Unknown", "???"])
    def test_unnamed(self, make_user, name: str | None) -> None:
        """Games without a usable name have nothing in common."""
        user = make_user()
        [xbox] = _sync(user, PLATFORM_XBOX, name)
        [steam] = _sync(user, PLATFORM_STEAM, name)

        assert steam.game_id != xbox.game_id

    def test_named_later(self, make_user) -> None:
        """A title is matched as soon as its name is known."""
        user = make_user()
        [xbox] = _sync(user, PLATFORM_XBOX, "Portal")
        _sync(user, PLATFORM_STEAM, None)
        [steam] = _sync(user, PLATFORM_STEAM, "Portal")

        assert steam.game_id == xbox.id

    def test_existing_titles_are_left_alone(
        self, make_user, make_title
    ) -> None:
        """Only new entries are combined automatically."""
        make_title(name="Portal", platform=PLATFORM_XBOX)
        old = make_title(
            name="Portal", platform=PLATFORM_STEAM, platform_title_id="0"
        )
        _sync(make_user(), PLATFORM_STEAM, "Portal")

        assert old.combined_into_id is None

    def test_title_made_by_achievement_sync(self, make_title) -> None:
        """Titles are also created when achievements are synced."""
        xbox = make_title(name="Portal", platform=PLATFORM_XBOX)
        steam = _upsert_title(PLATFORM_STEAM, "400", "PORTAL")

        assert steam.game_id == xbox.id


class TestDifferentGamesWithTheSameName:
    """Tests for telling games apart by their achievements."""

    @pytest.fixture()
    def sync(self, make_user) -> Callable[..., None]:
        """Return a function that syncs the achievements of a title."""
        user = make_user(xuid="1", steam_id="2", psn_id="3")

        def _sync_names(title: Title, *names: str) -> None:
            found = [
                AchievementData(achievement_id=str(i), achievement_name=name)
                for i, name in enumerate(names)
            ]
            api = MagicMock()
            api.get_user_achievements_for_title.return_value = found
            with (
                patch("src.api.sync.XboxAchievementAPI", return_value=api),
                patch("src.api.sync.SteamAchievementAPI", return_value=api),
                patch("src.api.sync.PSNAchievementAPI", return_value=api),
            ):
                sync_title_achievements(
                    user, title.platform, title.platform_title_id
                )

        return _sync_names

    @pytest.fixture()
    def pair(self, make_user) -> tuple[Title, Title]:
        """Two entries named "DOOM", combined because of their name."""
        user = make_user()
        [xbox] = _sync(user, PLATFORM_XBOX, "DOOM")
        [steam] = _sync(user, PLATFORM_STEAM, "DOOM")
        assert steam.game_id == xbox.id
        return xbox, steam

    def test_years_in_names(self, make_user) -> None:
        """Digits are a part of the name."""
        user = make_user()
        [xbox] = _sync(user, PLATFORM_XBOX, "DOOM (1993)")
        [steam] = _sync(user, PLATFORM_STEAM, "DOOM (2016)")

        assert steam.game_id != xbox.game_id

    @pytest.mark.parametrize("main_first", [True, False])
    def test_nothing_in_common(self, pair, sync, main_first: bool) -> None:
        """They are separated, whichever is synced last."""
        first, second = pair if main_first else pair[::-1]
        sync(first, "Knee-Deep in the Dead", "Inferno")
        assert first.game_id == second.game_id

        sync(second, "Shareware", "Argent Slayer")
        assert first.game_id != second.game_id

        # Later syncs and library updates do not combine them again.
        sync(first, "Knee-Deep in the Dead", "Inferno")
        assert first.game_id != second.game_id

    def test_one_in_common(self, pair, sync) -> None:
        """Platforms may have additional achievements."""
        sync(pair[0], "Shareware", "Xbox only")
        sync(pair[1], "SHAREWARE!", "Steam only", "Another")

        assert pair[0].game_id == pair[1].game_id

    def test_main_title_leaves(
        self, pair, sync, make_title, make_achievement
    ) -> None:
        """The remaining titles still belong together."""
        xbox, steam = pair
        psn = make_title(
            name="Doom", platform=PLATFORM_PSN, combined_into_id=xbox.id
        )
        make_achievement(psn, achievement_name="Shareware")
        sync(steam, "Shareware")
        sync(xbox, "Inferno")

        assert xbox.game_titles() == [xbox]
        assert steam.game_titles() == [steam, psn]

    @pytest.mark.parametrize("order", permutations(range(3)))
    def test_three_entries(
        self, make_title, sync, order: tuple[int, ...]
    ) -> None:
        """Regression test: two counterparts could end up separated."""
        old = make_title(name="DOOM", platform=PLATFORM_XBOX)
        steam, psn = (
            make_title(name="DOOM", platform=platform, combined_into_id=old.id)
            for platform in (PLATFORM_STEAM, PLATFORM_PSN)
        )
        names = [(old, "Inferno"), (steam, "Shareware"), (psn, "Shareware")]
        for i in order:
            sync(*names[i])

        assert old.game_titles() == [old]
        assert steam.game_titles() == [steam, psn]

    def test_named_after_achievements(self, make_user, sync) -> None:
        """Regression test: the match was not checked in this case."""
        user = make_user()
        [xbox] = _sync(user, PLATFORM_XBOX, "DOOM")
        [steam] = _sync(user, PLATFORM_STEAM, None)
        sync(xbox, "Inferno")
        sync(steam, "Shareware")
        _sync(user, PLATFORM_STEAM, "DOOM")

        assert steam.name == "DOOM"
        assert steam.game_id != xbox.game_id

    def test_same_name_combined_by_hand(self, make_title, sync) -> None:
        """Regression test: the first sync undid an explicit decision."""
        xbox = make_title(name="DOOM", platform=PLATFORM_XBOX)
        steam = make_title(name="DOOM", platform=PLATFORM_STEAM)
        combine_titles(xbox, steam)
        sync(xbox, "Inferno")
        sync(steam, "Hölle")

        assert steam.game_id == xbox.id

    def test_new_entry_of_game_combined_by_hand(
        self, make_user, make_title, sync
    ) -> None:
        """Entries that were added automatically are still checked."""
        xbox = make_title(name="DOOM", platform=PLATFORM_XBOX)
        steam = make_title(name="DOOM", platform=PLATFORM_STEAM)
        combine_titles(xbox, steam)
        [psn] = _sync(make_user(), PLATFORM_PSN, "DOOM")
        assert psn.game_id == xbox.id
        for title, name in ((xbox, "A"), (steam, "B"), (psn, "C")):
            sync(title, name)

        assert xbox.game_titles() == [xbox, steam]
        assert psn.game_id == psn.id

    def test_combined_by_hand(self, make_title, sync) -> None:
        """Whoever used the script knows better."""
        xbox = make_title(name="DOOM", platform=PLATFORM_XBOX)
        steam = make_title(name="DOOM (2016)", platform=PLATFORM_STEAM)
        combine_titles(xbox, steam)
        sync(xbox, "Inferno")
        sync(steam, "Shareware")

        assert steam.game_id == xbox.id

    def test_combined_by_hand_after_separation(self, pair, sync) -> None:
        """The script can also bring back titles with the same name."""
        sync(pair[0], "Inferno")
        sync(pair[1], "Hölle")
        combine_titles(*pair)
        sync(pair[1], "Hölle")

        assert pair[1].game_id == pair[0].id


class TestCombineTitles:
    """Tests for :func:`combine_titles`."""

    def test_combined_games(self, make_title) -> None:
        """Everything already combined with either game stays with it."""
        a, b, c, d = (make_title() for _ in range(4))
        combine_titles(a, b)
        combine_titles(c, d)

        # Neither argument has to be the main title of its game.
        assert combine_titles(b, d) == [c, d]
        assert [t.combined_into_id for t in (a, b, c, d)] == [
            None,
            a.id,
            a.id,
            a.id,
        ]
        assert d.game_titles() == [a, b, c, d]

    def test_same_game(self, make_title) -> None:
        """A game can not be combined with itself."""
        a, b = make_title(), make_title()
        combine_titles(a, b)
        for pair in ((a, a), (a, b), (b, a)):
            with pytest.raises(ValueError):
                combine_titles(*pair)

    def test_later_titles_match_every_name(self, make_user, make_title) -> None:
        """A new platform is matched with any name the game has."""
        xbox = make_title(name="Skyrim SE", platform=PLATFORM_XBOX)
        steam = make_title(name=SKYRIM, platform=PLATFORM_STEAM)
        combine_titles(xbox, steam)

        [psn] = _sync(make_user(), PLATFORM_PSN, SKYRIM)

        assert psn.game_id == xbox.id
