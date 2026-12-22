"""
User model representing a registered user.
"""

from flask_login import UserMixin

from . import db

#: Stored in ``password_hash`` for accounts created through SSO. It is not a
#: valid Werkzeug hash, so ``check_password_hash`` always rejects it, and the
#: column can stay ``NOT NULL`` (no migration for existing databases).
UNUSABLE_PASSWORD_HASH = "!"


class User(UserMixin, db.Model):
    """
    Represents a registered user.
    """

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String, unique=True, nullable=False)
    email = db.Column(db.String, unique=True, nullable=False)
    bio = db.Column(db.Text, default=None)
    password_hash = db.Column(db.String, nullable=False)
    xuid = db.Column(db.String, default=None)
    steam_id = db.Column(db.String, default=None)
    psn_id = db.Column(db.String, default=None)
    display_gamertags = db.Column(db.Boolean, default=False)
    achievement_count = db.Column(db.Integer, default=0)
    email_verified = db.Column(db.Boolean, nullable=False, default=False)

    @property
    def has_usable_password(self) -> bool:
        """Return ``True`` if the user can log in with a password."""
        return bool(self.password_hash) and (
            self.password_hash != UNUSABLE_PASSWORD_HASH
        )
