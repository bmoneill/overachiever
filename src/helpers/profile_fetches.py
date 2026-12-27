"""
Limits how often the profile of a platform account is retrieved.

Each account is queried at most once a day.  In between, the last answer is
used.  All functions but :func:`forget` commit, and must not be called while
the session has other changes.
"""

from __future__ import annotations

import time

from sqlalchemy import and_, or_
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
    now = int(time.time())
    _prune(platform, account_id, now)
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
            where=or_(
                ProfileFetch.fetched_at <= now - INTERVAL,
                and_(
                    ProfileFetch.name == "",
                    ProfileFetch.fetched_at <= now - ABANDONED_AFTER,
                ),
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
    """Keep the answer to a query that :func:`claim` allowed."""
    ProfileFetch.query.filter_by(
        platform=platform, account_id=account_id
    ).update({"name": name, "avatar_url": avatar_url})
    db.session.commit()


def release(platform: int, account_id: str) -> None:
    """Do not count a query that failed."""
    ProfileFetch.query.filter_by(
        platform=platform, account_id=account_id
    ).delete()
    db.session.commit()


def forget(platform: int, account_id: str) -> str:
    """
    Delete what is kept of an account.  The caller commits.

    :return: The picture URL that was kept, or an empty string.
    """
    _name, avatar_url = last_result(platform, account_id)
    ProfileFetch.query.filter_by(
        platform=platform, account_id=account_id
    ).delete()
    return avatar_url


def _prune(platform: int, account_id: str, now: int) -> None:
    """Delete the answers of other accounts that are no longer needed."""
    expired = ProfileFetch.query.filter(
        ProfileFetch.fetched_at <= now - INTERVAL,
        or_(
            ProfileFetch.platform != platform,
            ProfileFetch.account_id != account_id,
        ),
    )
    urls = [row.avatar_url for row in expired]
    if urls:
        expired.delete()
        db.session.commit()
        remove_unused(urls)
