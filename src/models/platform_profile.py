"""
Stored profiles of linked platform accounts.
"""

from . import db


class PlatformProfile(db.Model):
    """
    The name and picture of a platform account that a user has linked.

    Saved when the account is linked, so that showing it needs no request to
    the platform's API.
    """

    __tablename__ = "platform_profiles"

    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), primary_key=True)
    platform = db.Column(db.Integer, primary_key=True)
    account_id = db.Column(db.String, nullable=False)
    name = db.Column(db.String, nullable=False)
    # Where the picture was downloaded from.  Pages show the cached copy.
    avatar_url = db.Column(db.String, nullable=False, default="")
