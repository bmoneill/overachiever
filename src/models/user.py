"""
User model representing a registered user.
"""

from flask_login import UserMixin

from ..helpers.user_ids import new_user_id
from . import db


class User(UserMixin, db.Model):
    """
    Represents a registered user.
    """

    __tablename__ = "users"

    # Token of the login that loaded this user, see helpers/login_sessions.py.
    # Not a column, since a user can be logged in several times.
    login_token = None

    id = db.Column(db.Integer, primary_key=True, default=new_user_id)
    username = db.Column(db.String, unique=True, nullable=False)
    email = db.Column(db.String, unique=True, nullable=False)
    bio = db.Column(db.Text, default=None)
    password_hash = db.Column(db.String, nullable=False)
    xuid = db.Column(db.String, default=None)
    steam_id = db.Column(db.String, default=None)
    psn_id = db.Column(db.String, default=None)
    display_gamertags = db.Column(db.Boolean, default=False)
    # The platform whose picture is the profile picture, see helpers/avatars.py.
    avatar_platform = db.Column(db.Integer, default=None)
    achievement_count = db.Column(db.Integer, default=0)
    email_verified = db.Column(db.Boolean, nullable=False, default=False)
    # When the user agreed to the Terms and Privacy Policy, in UTC, and to
    # which version.  Empty for accounts made before this was recorded.
    terms_accepted_at = db.Column(db.DateTime, default=None)
    terms_version = db.Column(db.String, default=None)

    def get_id(self) -> str:
        """
        Return what Flask-Login stores in the cookies.

        This is the token of the login, not the user's ID, so that the server
        can revoke it.  Without a token, the result logs nobody in.
        """
        return self.login_token or ""


# An index, unlike a column constraint, can be added to an existing SQLite
# table.  Any number of users may still have no PSN account.
PSN_ID_INDEX = db.Index("uq_users_psn_id", User.psn_id, unique=True)

# SQLite ignores the case of ASCII letters only, which is enough for the names
# and addresses that new accounts can have.  Older databases do not have these
# indexes if their rows prevent it, see helpers/name_collisions.py.
USERNAME_INDEX = db.Index(
    "uq_users_username_nocase", User.username.collate("NOCASE"), unique=True
)
EMAIL_INDEX = db.Index(
    "uq_users_email_nocase", User.email.collate("NOCASE"), unique=True
)
