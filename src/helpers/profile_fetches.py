"""
Limits how often the profile of a platform account is retrieved.

Each account is queried at most once a day.  In between, the last answer is
used.  :func:`claim` and :func:`delete_expired` commit, and must not be called
while the session has other changes.  The caller commits after the others.
"""

from __future__ import annotations

import time

from sqlalchemy import and_, delete
from sqlalchemy.dialects.sqlite import insert

from ..models import db
from ..models.profile_fetch import ProfileFetch
from .avatar_files import remove_unused

INTERVAL: int = 24 * 60 * 60
# After this long, a request that never finished no longer counts.
ABANDONED_AFTER: int = 5 * 60


def claim(platform: int, account_id: str) -> bool:
    """
    Return whether the account may be queried now, and count it if so.

    Only one of several simultaneous callers is allowed to.
    """
    # An expired answer of this account goes as well, so that the name is empty
    # for as long as the new one is being waited for.
    delete_expired()
    now = int(time.time())
    statement = (
        insert(ProfileFetch)
        .values(
            platform=platform,
            account_id=account_id,
            fetched_at=now,
            name="",
            avatar_url="",
        )
        .on_conflict_do_update(
            index_elements=["platform", "account_id"],
            set_={"fetched_at": now},
            where=and_(
                ProfileFetch.name == "",
                ProfileFetch.fetched_at <= now - ABANDONED_AFTER,
            ),
        )
        .returning(ProfileFetch.platform)
    )
    claimed = db.session.execute(statement).first() is not None
    db.session.commit()
    return claimed


def last_result(platform: int, account_id: str) -> tuple[str, str]:
    """
    Return the name and picture URL that were last retrieved.

    Both are empty if the answer is still being waited for.
    """
    row = db.session.get(ProfileFetch, (platform, account_id))
    return (row.name, row.avatar_url) if row else ("", "")


def record(platform: int, account_id: str, name: str, avatar_url: str) -> None:
    """
    Keep the answer to a query.

    Nothing changes if the account was forgotten since, or if another request
    got an answer in the meantime.  Its picture could not be found otherwise.
    """
    ProfileFetch.query.filter_by(
        platform=platform, account_id=account_id, name=""
    ).update({"name": name, "avatar_url": avatar_url})


def release(platform: int, account_id: str) -> None:
    """
    Do not count a query that failed.

    Only call this if :func:`claim` allowed the query.  An answer that another
    request got in the meantime is kept.
    """
    ProfileFetch.query.filter_by(
        platform=platform, account_id=account_id, name=""
    ).delete()


def forget(platform: int, account_id: str) -> str:
    """
    Delete what is kept of an account.

    :return: The picture URL that was kept, or an empty string.
    """
    _name, avatar_url = last_result(platform, account_id)
    ProfileFetch.query.filter_by(
        platform=platform, account_id=account_id
    ).delete()
    return avatar_url


def delete_expired() -> None:
    """Delete the answers that are a day old, and pictures only they used."""
    # In one statement, so that no answer can arrive between reading a row and
    # deleting it.
    statement = (
        delete(ProfileFetch)
        .where(ProfileFetch.fetched_at <= int(time.time()) - INTERVAL)
        .returning(ProfileFetch.avatar_url)
    )
    urls = db.session.scalars(statement).all()
    db.session.commit()
    remove_unused(urls)
