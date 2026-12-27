"""Tests for :mod:`src.helpers.user_ids`."""

from __future__ import annotations

from src.helpers.user_ids import new_user_id
from src.models.user import User


def test_ids_do_not_collide_with_counted_ones() -> None:
    """IDs are unlike those of older users, and exact in JavaScript."""
    ids = {new_user_id() for _ in range(1000)}

    assert len(ids) == 1000
    assert all(2**32 <= user_id < 2**53 for user_id in ids)


def test_id_of_deleted_user_is_not_reused(db_session, make_user) -> None:
    """The next user must not inherit what still refers to the last one."""
    deleted_id = make_user().id
    User.query.filter_by(id=deleted_id).delete()
    db_session.commit()

    assert make_user().id != deleted_id


def test_older_users_keep_their_id(db_session, make_user) -> None:
    """Users who were numbered from 1 can still be found by their ID."""
    older = make_user(id=1)
    newer = make_user()
    db_session.commit()

    assert db_session.get(User, 1) is older
    assert db_session.get(User, newer.id) is newer
