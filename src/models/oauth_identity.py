"""
OAuthIdentity model linking a user to an external SSO identity.
"""

from __future__ import annotations

from datetime import datetime

from . import db


class OAuthIdentity(db.Model):
    """
    A verified identity at an external provider (Google, Microsoft, Steam).

    ``subject`` is the provider's stable user identifier (the OIDC ``sub``
    claim, or the SteamID64 for Steam). Email addresses are never used as
    the key because they can change and are not verified by every provider.
    """

    __tablename__ = "oauth_identities"
    __table_args__ = (
        db.UniqueConstraint("provider", "subject", name="uq_provider_subject"),
        db.UniqueConstraint("user_id", "provider", name="uq_user_provider"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=False, index=True
    )
    provider = db.Column(db.String(32), nullable=False)
    subject = db.Column(db.String(255), nullable=False)
    email = db.Column(db.String, default=None)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    user = db.relationship(
        "User",
        backref=db.backref("oauth_identities", lazy="dynamic"),
    )

    @classmethod
    def find(cls, provider: str, subject: str) -> "OAuthIdentity | None":
        """Return the identity for ``(provider, subject)`` or ``None``."""
        return cls.query.filter_by(provider=provider, subject=subject).first()
