"""ProfileFetch model recording when a platform account was last queried."""

from __future__ import annotations

from . import db


class ProfileFetch(db.Model):
    """
    The latest profile retrieved for a platform account, kept for a day.

    It outlives the link to the account, so that linking it again does not
    query the platform again.  See :mod:`src.helpers.profile_fetches`.

    Attributes:
        platform: The platform of the account.
        account_id: The platform's ID of the account.
        fetched_at: Unix time at which the platform was asked.
        name: Profile name.  Empty while the answer is being waited for.
        avatar_url: Where the picture is, if there is one.
    """

    __tablename__ = "profile_fetches"

    platform: int = db.Column(db.Integer, primary_key=True)
    account_id: str = db.Column(db.String, primary_key=True)
    fetched_at: int = db.Column(db.Integer, nullable=False, index=True)
    name: str = db.Column(db.String, nullable=False, default="")
    avatar_url: str = db.Column(db.String, nullable=False, default="")
