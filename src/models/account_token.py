"""AccountToken model for links that change how a user logs in."""

from __future__ import annotations

from . import db


class AccountToken(db.Model):
    """
    A link that was sent to ``email``, to reset a password or confirm a change.

    Only a hash of the token in the link is stored, so that reading the database
    does not allow taking over accounts.  See :mod:`src.helpers.account_tokens`,
    which maintains the rows.
    """

    __tablename__ = "account_tokens"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=False, index=True
    )
    purpose = db.Column(db.String, nullable=False)
    email = db.Column(db.String, nullable=False)
    token_hash = db.Column(db.String(64), unique=True, nullable=False)
    # In UTC.
    expires_at = db.Column(db.DateTime, nullable=False, index=True)
