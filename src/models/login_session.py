"""
LoginSession model for logins that the server can revoke.
"""

from . import db


class LoginSession(db.Model):
    """
    One login of a user in one browser.

    The cookies of that browser hold a random token.  Deleting the row makes
    the token, and every copy of it, useless.  Only a hash of it is stored, so
    that reading the database does not allow logging in.
    """

    __tablename__ = "login_sessions"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=False, index=True
    )
    token_hash = db.Column(db.String(64), unique=True, nullable=False)
    # In UTC.
    expires_at = db.Column(db.DateTime, nullable=False, index=True)
