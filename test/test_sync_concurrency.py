"""Regression tests for syncs that run while others use the site.

These use a database file, as in production, so that several connections with
their own transactions are possible.
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Generator
from unittest.mock import patch

import pytest
import requests
from flask import Flask
from sqlalchemy import event
from sqlalchemy.exc import OperationalError
from werkzeug.exceptions import NotFound

from src.api.achievement_api import AchievementAPIError, AchievementData
from src.api.library import LibraryEntry, save_library
from src.api.sync import sync_title_achievements, sync_user_games
from src.helpers import image_cache
from src.helpers.game_matching import combine_titles
from src.helpers.platform import PLATFORM_PSN, PLATFORM_STEAM, PLATFORM_XBOX
from src.models import db
from src.models.achievement import Achievement
from src.models.title import Title
from src.models.user import User
from src.models.user_achievement import UserAchievement
from src.models.user_title import UserTitle

# Tests replace the reference to this function in other modules.
_get_image_path = image_cache.get_image_path

# Until one of these is run, others can still change the user's rows.
LOCK_OR_UPDATE = ("BEGIN IMMEDIATE", "UPDATE user")


@pytest.fixture()
def db_path(tmp_path: Path) -> Path:
    """Path of the database file."""
    return tmp_path / "test.db"


@pytest.fixture()
def user(db_path: Path) -> Generator[User, None, None]:
    """A user with a linked Steam account, in a database file."""
    app = Flask(__name__)
    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_path}"
    db.init_app(app)
    with app.test_request_context("/"):
        db.create_all()
        user = User(
            username="u", email="u@example.com", password_hash="h", steam_id="7"
        )
        db.session.add(user)
        db.session.commit()
        yield user
        db.session.remove()
        db.engine.dispose()


def _steam_library(path: str, params: dict | None = None) -> dict:
    """Answer Steam requests about a library of three games."""
    if "GetOwnedGames" in path:
        return {"games": [{"appid": i, "name": f"G{i}"} for i in (1, 2, 3)]}
    return {"games": []}


def _once_before(
    prefix: str | tuple[str, ...], db_path: Path, statement: str
) -> list[str]:
    """Run ``statement`` on another connection before the next given query.

    This is what happens when two requests both find a row missing.  Returns
    a list that contains ``statement`` once it was run.
    """
    done: list[str] = []

    def interfere(_conn, _cursor, sql, *_args) -> None:
        if not done and sql.startswith(prefix):
            done.append(statement)
            with sqlite3.connect(db_path, timeout=0) as other:
                other.execute(statement)

    event.listen(db.engine, "before_cursor_execute", interfere)
    return done


@patch("src.api.sync.steam_get", _steam_library)
class TestLibrarySync:
    """Syncing a library must not get in the way of other requests."""

    def test_images_are_not_downloaded_by_the_request(
        self, user: User, tmp_path: Path
    ) -> None:
        """The request would hold the write lock while it downloads."""
        threads = []

        def fake_get(*_args: object, **_kwargs: object) -> None:
            threads.append(threading.current_thread())
            raise requests.ConnectionError

        with (
            patch.object(image_cache, "IMAGE_CACHE_DIR", str(tmp_path / "i")),
            patch.object(image_cache.requests, "get", fake_get),
            patch("src.helpers.image_cache.get_image_path", _get_image_path),
        ):
            assert sync_user_games(user) == []
            image_cache._downloads.join()

        assert UserTitle.query.count() == 3
        assert len(threads) == 3
        assert threading.current_thread() not in threads

    @pytest.mark.parametrize(
        "statement",
        [
            "INSERT INTO titles (name, platform, platform_title_id)"
            " VALUES ('G1', 2, '1')",
            "INSERT INTO user_titles (user_id, title_id) VALUES ({user_id}, 1)",
        ],
    )
    def test_simultaneous_first_syncs(
        self, user: User, db_path: Path, statement: str
    ) -> None:
        """Rows created by another request in the meantime are no error."""
        if "user_titles" in statement:
            # Only the user's own rows are missing.
            sync_user_games(user)
            UserTitle.query.delete()
            db.session.commit()
        interfered = _once_before(
            # Rows are only added under a lock.
            "BEGIN IMMEDIATE",
            db_path,
            statement.format(user_id=user.id),
        )

        assert sync_user_games(user) == []

        assert interfered
        assert Title.query.count() == 3
        assert UserTitle.query.filter_by(user_id=user.id).count() == 3
        assert UserTitle.query.count() == 3

    @pytest.mark.parametrize(
        "prefix", ["SELECT users.achievement_count", "BEGIN IMMEDIATE"]
    )
    def test_newer_count_is_kept(
        self, user: User, db_path: Path, prefix: str
    ) -> None:
        """Regression test: the count was replaced with an outdated total."""
        sync_user_games(user)
        user.achievement_count = 3
        db.session.commit()
        interfered = [
            _once_before(prefix, db_path, statement)
            for statement in (
                "UPDATE user_titles SET current_achievements = 5"
                " WHERE title_id = 1",
                "UPDATE users SET achievement_count = 5",
            )
        ]

        sync_user_games(user)

        assert all(interfered)
        assert user.achievement_count == 5

    @pytest.mark.parametrize(
        ("platform", "combined_into", "expected"),
        [
            # Another edition on the same platform took the place.
            (PLATFORM_STEAM, "1", None),
            # The same game was added on another platform.
            (PLATFORM_PSN, "NULL", 1),
        ],
    )
    def test_simultaneous_matching(
        self,
        user: User,
        db_path: Path,
        platform: int,
        combined_into: str,
        expected: int | None,
    ) -> None:
        """Regression test: games were matched using outdated rows."""
        if combined_into == "1":
            db.session.add(
                Title(name="G1", platform=PLATFORM_XBOX, platform_title_id="x")
            )
            db.session.commit()
        interfered = _once_before(
            "BEGIN IMMEDIATE",
            db_path,
            "INSERT INTO titles (name, platform, platform_title_id,"
            f" combined_into_id) VALUES ('G1', {platform}, 'other',"
            f" {combined_into})",
        )

        assert sync_user_games(user) == []

        assert interfered
        title = Title.query.filter_by(platform_title_id="1").one()
        assert title.combined_into_id == expected

    @pytest.mark.parametrize(
        ("change", "expected"),
        [
            # It was matched with the first of two games.
            ("combined_into_id = 1", 1),
            # It was also taken out of that game by hand.
            ("matched_manually = 1", None),
        ],
    )
    def test_named_by_another_sync(
        self, user: User, db_path: Path, change: str, expected: int | None
    ) -> None:
        """Regression test: an existing title was matched a second time."""
        for name, platform in (
            ("G1", PLATFORM_XBOX),
            ("G1", PLATFORM_PSN),
            ("Unknown Title", PLATFORM_STEAM),
        ):
            db.session.add(
                Title(name=name, platform=platform, platform_title_id="1")
            )
            db.session.flush()
        db.session.commit()
        interfered = _once_before(
            "BEGIN IMMEDIATE",
            db_path,
            f"UPDATE titles SET name = 'G1', {change} WHERE id = 3",
        )

        assert sync_user_games(user) == []

        assert interfered
        title = db.session.get(Title, 3)
        assert title.name == "G1"
        assert title.combined_into_id == expected

    def test_others_have_to_wait_while_matching(
        self, user: User, db_path: Path
    ) -> None:
        """Nobody can change the games between reading and writing."""
        with pytest.raises(OperationalError, match="locked"):
            _once_before(
                "INSERT INTO titles ",
                db_path,
                "INSERT INTO titles (name, platform, platform_title_id)"
                " VALUES ('G1', 2, 'other')",
            )
            sync_user_games(user)


class TestChangesByHand:
    """The scripts can be used while the site is running."""

    @pytest.fixture()
    def titles(self, user: User) -> list[Title]:
        """The same game on two platforms."""
        titles = [
            Title(name="G1", platform=platform, platform_title_id="1")
            for platform in (PLATFORM_XBOX, PLATFORM_STEAM)
        ]
        db.session.add_all(titles)
        db.session.commit()
        # Loaded before the other request changes something.
        assert [title.combined_into_id for title in titles] == [None, None]
        return titles

    def test_combine(self, titles: list[Title], db_path: Path) -> None:
        """Regression test: an entry added meanwhile was left behind."""
        interfered = _once_before(
            "BEGIN IMMEDIATE",
            db_path,
            "INSERT INTO titles (name, platform, platform_title_id,"
            " combined_into_id) VALUES ('G1', 0, '1', 2)",
        )
        combine_titles(*titles)
        db.session.commit()

        assert interfered
        assert [t.id for t in titles[0].game_titles()] == [1, 2, 3]

    def test_already_combined(self, titles: list[Title], db_path: Path) -> None:
        """Outdated rows are not mistaken for the current ones."""
        _once_before(
            "BEGIN IMMEDIATE",
            db_path,
            "UPDATE titles SET combined_into_id = 1 WHERE id = 2",
        )
        with pytest.raises(ValueError):
            combine_titles(*titles)


class TestGameLookup:
    """Games can change after one of their titles was loaded."""

    @pytest.fixture()
    def titles(self, user: User) -> list[Title]:
        """The same game on two platforms, combined."""
        titles = [
            Title(name="G1", platform=platform, platform_title_id="1")
            for platform in (PLATFORM_XBOX, PLATFORM_STEAM)
        ]
        db.session.add_all(titles)
        db.session.flush()
        titles[1].combined_into_id = titles[0].id
        db.session.commit()
        assert [title.game_id for title in titles] == [1, 1]
        return titles

    def test_separated(self, titles: list[Title], db_path: Path) -> None:
        """Regression test: the title itself was missing."""
        with sqlite3.connect(db_path) as other:
            other.execute("UPDATE titles SET combined_into_id = NULL")

        assert titles[1].game_titles() == [titles[1]]
        assert titles[1].game_id == titles[1].id

    def test_combined(self, titles: list[Title], db_path: Path) -> None:
        """New entries of the game are found as well."""
        with sqlite3.connect(db_path) as other:
            other.execute(
                "INSERT INTO titles (name, platform, platform_title_id)"
                " VALUES ('G1', 0, '1')"
            )
            other.execute("UPDATE titles SET combined_into_id = 3 WHERE id < 3")

        assert [t.id for t in titles[0].game_titles()] == [3, 1, 2]
        assert [title.game_id for title in titles] == [3, 3]


class TestTitleSync:
    """The same applies to the achievements of a single title."""

    def test_simultaneous_first_syncs(self, user: User, db_path: Path) -> None:
        """An achievement created in the meantime is used, not duplicated."""
        db.session.add(
            Title(
                name="G1",
                platform=2,
                platform_title_id="1",
                # Correct already, so that nothing is written before the
                # achievement.
                total_achievements=1,
            )
        )
        db.session.commit()
        interfered = _once_before(
            # The achievements are inserted under a lock.
            "BEGIN IMMEDIATE",
            db_path,
            "INSERT INTO achievements (achievement_id, title_id,"
            " achievement_name) VALUES ('A', 1, 'First')",
        )
        schema = {"achievements": [{"name": "A", "displayName": "First"}]}
        player = {
            "success": True,
            "achievements": [{"apiname": "A", "achieved": 0}],
        }

        with patch(
            "src.api.steam.steam_get",
            return_value={
                "game": {"availableGameStats": schema},
                "playerstats": player,
            },
        ):
            sync_title_achievements(user, PLATFORM_STEAM, "1")

        assert interfered
        assert Achievement.query.one().achievement_name == "First"


class TestUnlinkedAccounts:
    """Users can unlink an account while its data is being saved."""

    @pytest.mark.parametrize("new_game", [False, True])
    def test_loaded_library_is_not_updated(
        self, user: User, db_path: Path, new_game: bool
    ) -> None:
        """Games that were deleted after they were loaded stay deleted."""
        with patch("src.api.sync.steam_get", _steam_library):
            sync_user_games(user)
        entries = [LibraryEntry("1", last_played="2024-06-01T00:00:00Z")]
        if new_game:
            # Matching it with other games locks the database earlier.
            entries.append(LibraryEntry("4", name="G4"))
        user_id = user.id
        interfered = [
            _once_before(LOCK_OR_UPDATE, db_path, statement)
            for statement in (
                "DELETE FROM user_titles",
                "UPDATE users SET steam_id = NULL",
            )
        ]

        with pytest.raises(AchievementAPIError, match="no longer linked"):
            save_library(user_id, PLATFORM_STEAM, "7", entries)

        assert all(interfered)
        assert UserTitle.query.count() == 0
        assert Title.query.count() == 3


class TestDeletedAccounts:
    """Users can delete their account while a platform is still answering.

    Rows saved for them afterwards would belong to nobody, and the home page
    could not show who unlocked an achievement.
    """

    @staticmethod
    def _delete_user(db_path: Path) -> None:
        """Delete the user, as another request does."""
        with sqlite3.connect(db_path, timeout=0) as other:
            other.execute("DELETE FROM users")

    def test_library_is_not_saved(self, user: User, db_path: Path) -> None:
        """No games are added to a deleted user."""

        def answer(path: str, params: dict | None = None) -> dict:
            """Answer after the user was deleted."""
            self._delete_user(db_path)
            return _steam_library(path, params)

        with (
            patch("src.api.sync.steam_get", answer),
            pytest.raises(NotFound),
        ):
            sync_user_games(user)

        assert UserTitle.query.count() == 0

    def test_unlocks_are_not_saved(self, user: User, db_path: Path) -> None:
        """No achievements are added to a deleted user."""

        def answer(*_args: str) -> list[AchievementData]:
            """Answer after the user was deleted."""
            self._delete_user(db_path)
            return [
                AchievementData(
                    achievement_id="A",
                    achievement_name="First",
                    unlocked=True,
                    time_unlocked="2024-06-01T00:00:00Z",
                )
            ]

        with (
            patch(
                "src.api.sync.SteamAchievementAPI"
                ".get_user_achievements_for_title",
                side_effect=answer,
            ),
            pytest.raises(NotFound),
        ):
            sync_title_achievements(user, PLATFORM_STEAM, "1")

        assert UserAchievement.query.count() == 0

    @pytest.mark.parametrize("new_game", [False, True])
    def test_loaded_library_is_not_updated(
        self, user: User, db_path: Path, new_game: bool
    ) -> None:
        """Rows that were deleted after they were loaded are no error."""
        with patch("src.api.sync.steam_get", _steam_library):
            sync_user_games(user)
        UserTitle.query.update({"last_played": "2000-01-01T00:00:00Z"})
        db.session.commit()
        entries = [LibraryEntry("1", last_played="2024-06-01T00:00:00Z")]
        if new_game:
            # Matching it with other games locks the database earlier.
            entries.append(LibraryEntry("4", name="G4"))
        user_id = user.id
        interfered = [
            _once_before(LOCK_OR_UPDATE, db_path, f"DELETE FROM {table}")
            for table in ("user_titles", "users")
        ]

        with pytest.raises(NotFound):
            save_library(user_id, PLATFORM_STEAM, "7", entries)

        assert all(interfered)
        assert UserTitle.query.count() == 0
        assert Title.query.count() == 3

    def test_loaded_unlocks_are_not_updated(
        self, user: User, db_path: Path
    ) -> None:
        """The same applies to achievements."""
        unlock = AchievementData(
            achievement_id="A", achievement_name="First", unlocked=True
        )
        with patch(
            "src.api.sync.SteamAchievementAPI.get_user_achievements_for_title",
            return_value=[unlock],
        ):
            sync_title_achievements(user, PLATFORM_STEAM, "1")
            assert UserAchievement.query.count() == 1
            unlock.time_unlocked = "2024-06-01T00:00:00Z"
            interfered = [
                _once_before(LOCK_OR_UPDATE, db_path, f"DELETE FROM {table}")
                for table in ("user_achievements", "users")
            ]

            with pytest.raises(NotFound):
                sync_title_achievements(user, PLATFORM_STEAM, "1")

        assert all(interfered)
        assert UserAchievement.query.count() == 0

    def test_count_is_not_updated(self, user: User, db_path: Path) -> None:
        """The number of achievements is saved after the library."""
        with patch("src.api.sync.steam_get", _steam_library):
            sync_user_games(user)
            user.achievement_count = 5
            db.session.commit()
            interfered = _once_before(
                LOCK_OR_UPDATE, db_path, "DELETE FROM users"
            )

            with pytest.raises(NotFound):
                sync_user_games(user)

        assert interfered

    def test_deleted_during_failed_request(
        self, user: User, db_path: Path
    ) -> None:
        """No library is saved then, but the count still is."""
        user.achievement_count = 5
        db.session.commit()

        def fail(*_args: object, **_kwargs: object) -> None:
            """Fail after the user was deleted."""
            self._delete_user(db_path)
            raise AchievementAPIError("down")

        with (
            patch("src.api.sync.steam_get", fail),
            pytest.raises(NotFound),
        ):
            sync_user_games(user)
