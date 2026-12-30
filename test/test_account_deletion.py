"""Tests for :mod:`src.helpers.account_deletion`."""

from __future__ import annotations

from typing import Callable

import pytest
from sqlalchemy import Column
from werkzeug.exceptions import NotFound

from src.helpers import account_tokens, login_sessions
from src.helpers.account_deletion import abort_if_deleted, delete_account
from src.models import db
from src.models.achievement import Achievement
from src.models.email_verification_token import EmailVerificationToken
from src.models.guide import Guide
from src.models.guide_rating import GuideRating
from src.models.guide_report import GuideReport
from src.models.platform_profile import PlatformProfile
from src.models.title import Title
from src.models.user import User
from src.models.user_title import UserTitle


def _columns_naming_users() -> list[Column]:
    """Return every column of the database that refers to a user."""
    return [
        column
        for table in db.metadata.sorted_tables
        for column in table.columns
        if any(key.target_fullname == "users.id" for key in column.foreign_keys)
    ]


def _count(column: Column, user_id: int) -> int:
    """Return how many rows refer to a user in ``column``."""
    return db.session.query(column).filter(column == user_id).count()


@pytest.fixture()
def make_full_user(
    db_session,
    make_user,
    make_guide,
    make_guide_rating,
    make_pinned_achievement,
    make_pinned_game,
    make_user_achievement,
    make_user_follow,
    make_user_title,
) -> Callable[[], User]:
    """Return a function that creates a user with data of every kind."""

    def _make() -> User:
        user = make_user()
        make_guide(user=user)
        make_guide_rating(user=user)
        db_session.add(GuideReport(guide_id=make_guide().id, user_id=user.id))
        make_pinned_achievement(user=user)
        make_pinned_game(user=user)
        make_user_achievement(user=user)
        make_user_follow(follower=user)
        make_user_follow(followed=user)
        make_user_title(user=user)
        db_session.add(
            PlatformProfile(
                user_id=user.id, platform=1, account_id="1", name="Player"
            )
        )
        login_sessions.create(user.id)
        EmailVerificationToken.create_for_user(user.id)
        account_tokens.create(
            user.id, account_tokens.PASSWORD_RESET, user.email
        )
        db_session.commit()
        return user

    return _make


class TestDeleteAccount:
    """Tests for :func:`delete_account`."""

    def test_nothing_refers_to_the_user_afterwards(
        self, db_session, make_full_user
    ) -> None:
        """All rows of the user are gone.

        If this fails after adding a model, extend both the fixture above and
        :func:`delete_account`.
        """
        user_id = make_full_user().id
        columns = _columns_naming_users()
        missing = [str(c) for c in columns if _count(c, user_id) == 0]
        assert not missing, "The fixture has no data for these columns"

        delete_account(user_id)
        db_session.commit()

        assert db_session.get(User, user_id) is None
        left = [str(c) for c in columns if _count(c, user_id) > 0]
        assert not left

    def test_other_users_are_unaffected(
        self, db_session, make_full_user
    ) -> None:
        """Everyone else keeps their account and data."""
        user_id = make_full_user().id
        other_id = make_full_user().id
        columns = _columns_naming_users()
        before = [_count(column, other_id) for column in columns]

        delete_account(user_id)
        db_session.commit()

        assert db_session.get(User, other_id) is not None
        assert [_count(column, other_id) for column in columns] == before

    def test_guides_stay_without_author(
        self, db_session, make_user, make_guide, make_guide_rating
    ) -> None:
        """Others can still read the guides, and their ratings remain."""
        author = make_user()
        guide_id = make_guide(user=author, note="Useful").id
        make_guide_rating(guide=db_session.get(Guide, guide_id))
        db_session.commit()

        delete_account(author.id)
        db_session.commit()

        guide = db_session.get(Guide, guide_id)
        assert guide.author is None
        assert guide.note == "Useful"
        assert GuideRating.get_counts(guide_id) == (1, 0)

    def test_shared_games_stay(self, db_session, make_full_user) -> None:
        """Games and achievements belong to all players."""
        user_id = make_full_user().id
        before = Title.query.count(), Achievement.query.count()

        delete_account(user_id)
        db_session.commit()

        assert (Title.query.count(), Achievement.query.count()) == before

    def test_locks_the_database_before_reading(
        self, db_session, make_full_user, record_queries
    ) -> None:
        """No picture can be saved after it looked for the ones to delete."""
        user_id = make_full_user().id

        with record_queries() as queries:
            delete_account(user_id)

        assert queries[0] == "BEGIN IMMEDIATE"

    def test_is_undone_by_a_rollback(self, db_session, make_full_user) -> None:
        """The caller decides when to commit, so nothing is half deleted."""
        user_id = make_full_user().id

        delete_account(user_id)
        db_session.rollback()

        assert db_session.get(User, user_id) is not None
        assert all(_count(c, user_id) > 0 for c in _columns_naming_users())


class TestAbortIfDeleted:
    """Tests for :func:`abort_if_deleted`."""

    def test_keeps_changes_of_existing_users(
        self, db_session, make_user, make_title
    ) -> None:
        """Nothing happens if the user still exists."""
        user, title = make_user(), make_title()
        db_session.add(UserTitle(user_id=user.id, title_id=title.id))

        abort_if_deleted(user.id)
        db_session.commit()

        assert UserTitle.query.count() == 1

    def test_discards_changes_of_deleted_users(
        self, db_session, make_user, make_title
    ) -> None:
        """Data of a deleted user is not saved."""
        user_id, title_id = make_user().id, make_title().id
        delete_account(user_id)
        db_session.commit()
        db_session.add(UserTitle(user_id=user_id, title_id=title_id))

        with pytest.raises(NotFound):
            abort_if_deleted(user_id)
        db_session.commit()

        assert UserTitle.query.count() == 0
