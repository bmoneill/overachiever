"""Tests for :mod:`src.api.library`."""

from __future__ import annotations

import pytest
from sqlalchemy import event

from src.api.library import LibraryEntry, save_library
from src.helpers.platform import PLATFORM_STEAM, PLATFORM_XBOX
from src.models import db
from src.models.title import Title
from src.models.user import User
from src.models.user_title import UserTitle


@pytest.fixture()
def user(make_user, db_session) -> User:
    """The owner of the library."""
    user = make_user(xuid="1", steam_id="1")
    db_session.commit()
    return user


def _entry(title_id: str = "7", **overrides) -> LibraryEntry:
    """Return an entry in which everything is known."""
    values = {
        "name": f"Game {title_id}",
        "image_path": f"/static/img/{title_id}",
        "media_type": "Game",
        "total_achievements": 10,
        "current_achievements": 5,
        "progress_percentage": 50,
        "last_played": "2024-06-01T00:00:00Z",
    }
    return LibraryEntry(title_id, **(values | overrides))


class TestSaveLibrary:
    """Tests for :func:`save_library`."""

    def test_creates_rows(self, user: User) -> None:
        """New games get a title and a row for the user."""
        save_library(user.id, PLATFORM_XBOX, "1", [_entry("7"), _entry("8")])

        row = UserTitle.query.join(Title).filter_by(platform_title_id="7").one()
        assert UserTitle.query.count() == 2
        assert row.user_id == user.id
        assert row.current_achievements == 5
        assert row.progress_percentage == 50
        assert row.last_played == "2024-06-01T00:00:00Z"
        assert row.title.name == "Game 7"
        assert row.title.platform == PLATFORM_XBOX
        assert row.title.image_url == "/static/img/7"
        assert row.title.media_type == "Game"
        assert row.title.total_achievements == 10

    def test_updates_progress(self, user: User) -> None:
        """Existing rows are updated instead of duplicated."""
        save_library(user.id, PLATFORM_XBOX, "1", [_entry()])
        save_library(
            user.id,
            PLATFORM_XBOX,
            "1",
            [
                _entry(
                    current_achievements=8,
                    progress_percentage=80,
                    last_played="2024-07-01T00:00:00Z",
                )
            ],
        )

        row = UserTitle.query.one()
        assert row.current_achievements == 8
        assert row.progress_percentage == 80
        assert row.last_played == "2024-07-01T00:00:00Z"

    def test_unknown_values_do_not_overwrite(self, user: User) -> None:
        """Progress is unknown when a request was refused or has failed."""
        save_library(user.id, PLATFORM_XBOX, "1", [_entry()])
        save_library(user.id, PLATFORM_XBOX, "1", [LibraryEntry("7", "Game 7")])

        row = UserTitle.query.one()
        assert row.current_achievements == 5
        assert row.progress_percentage == 50
        assert row.last_played == "2024-06-01T00:00:00Z"
        assert row.title.image_url == "/static/img/7"
        assert row.title.media_type == "Game"

    def test_corrects_image_and_media_type(
        self, user: User, make_title, db_session
    ) -> None:
        """Regression test: a wrong media type was kept forever."""
        title = make_title(
            platform=PLATFORM_XBOX,
            platform_title_id="7",
            image_url="http://evil.example/static/img/x",
            media_type="Xbox360Game",
        )
        db_session.commit()

        save_library(user.id, PLATFORM_XBOX, "1", [_entry()])

        assert title.image_url == "/static/img/7"
        assert title.media_type == "Game"

    def test_corrects_name(self, user: User, make_title, db_session) -> None:
        """Regression test: made-up names stayed after a sync."""
        title = make_title(
            platform=PLATFORM_XBOX, platform_title_id="7", name="BUY PILLS"
        )
        db_session.commit()

        save_library(user.id, PLATFORM_XBOX, "1", [_entry()])
        assert title.name == "Game 7"

        save_library(user.id, PLATFORM_XBOX, "1", [LibraryEntry("7")])
        assert title.name == "Game 7"

    @pytest.mark.parametrize(
        ("reported", "expected"), [(12, 12), (8, 10), (0, 10), (None, 10)]
    )
    def test_total_only_grows(
        self, user: User, reported: int | None, expected: int
    ) -> None:
        """Regression test: achievements added to a game were not counted.

        The platforms sometimes report no total, or one that is too low.
        """
        save_library(user.id, PLATFORM_XBOX, "1", [_entry()])
        save_library(
            user.id, PLATFORM_XBOX, "1", [_entry(total_achievements=reported)]
        )

        assert Title.query.one().total_achievements == expected

    def test_name_is_not_required(self, user: User) -> None:
        """Games are listed even if the platform does not name them."""
        save_library(user.id, PLATFORM_XBOX, "1", [LibraryEntry("7")])

        title = Title.query.one()
        assert title.name == "Unknown Title"
        assert title.total_achievements == 0

    def test_rows_of_others_are_untouched(self, user: User, make_user) -> None:
        """Users share titles, but not their progress.  IDs are per platform."""
        other = make_user(xuid="1")
        save_library(other.id, PLATFORM_XBOX, "1", [_entry()])
        save_library(
            user.id, PLATFORM_XBOX, "1", [_entry(current_achievements=1)]
        )
        save_library(
            user.id, PLATFORM_STEAM, "1", [_entry(current_achievements=2)]
        )

        assert Title.query.count() == 2
        row = UserTitle.query.filter_by(user_id=other.id).one()
        assert row.current_achievements == 5

    def test_repeated_games_are_saved_once(self, user: User) -> None:
        """The platform listing a game twice is not an error."""
        save_library(user.id, PLATFORM_XBOX, "1", [_entry(), _entry()])

        assert UserTitle.query.count() == 1

    def test_unchanged_library_does_not_lock_the_database(
        self, user: User, record_queries
    ) -> None:
        """Looking at a library must not have to wait for others to write."""
        save_library(user.id, PLATFORM_XBOX, "1", [_entry()])
        user_id = user.id

        with record_queries() as queries:
            save_library(user_id, PLATFORM_XBOX, "1", [_entry()])

        assert queries
        assert all(query.startswith("SELECT") for query in queries)

    def test_everything_is_read_before_the_first_write(
        self, user: User
    ) -> None:
        """Regression test: large libraries locked the database for seconds.

        SQLite is locked from the first change until the commit, and looking
        up thousands of rows one by one in between took far too long.
        """
        save_library(
            user.id,
            PLATFORM_XBOX,
            "1",
            [_entry(str(i)) for i in range(0, 1200, 2)],
        )
        user_id = user.id  # Loaded here, since it would count as a read.
        kinds: list[str] = []

        def record(_conn, _cursor, sql, *_args) -> None:
            kinds.append(sql.split()[0])

        entries = [_entry(str(i), current_achievements=6) for i in range(1200)]
        event.listen(db.engine, "before_cursor_execute", record)
        try:
            save_library(user_id, PLATFORM_XBOX, "1", entries)
        finally:
            event.remove(db.engine, "before_cursor_execute", record)

        assert UserTitle.query.filter_by(current_achievements=6).count() == 1200
        # Under the lock, one query reads the games to combine new ones with,
        # and one checks that the user still exists.
        locked = kinds.index("BEGIN")
        assert kinds[:locked] == ["SELECT"] * locked
        assert locked <= 4
        assert kinds[locked + 1 : locked + 3] == ["SELECT"] * 2
        assert "SELECT" not in kinds[locked + 3 :]
        assert {"INSERT", "UPDATE"} <= set(kinds)
