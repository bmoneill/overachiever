"""RateLimitCounter model counting how often something happened recently."""

from __future__ import annotations

from . import db


class RateLimitCounter(db.Model):
    """
    Number of times an action happened within one fixed window of time.

    The counters live in the database so that all worker processes share them.
    See :mod:`src.helpers.rate_limit`, which maintains the rows.
    """

    __tablename__ = "rate_limit_counters"

    key: str = db.Column(db.String, primary_key=True)
    window_start: int = db.Column(db.Integer, primary_key=True)
    expires_at: int = db.Column(db.Integer, nullable=False, index=True)
    count: int = db.Column(db.Integer, nullable=False)
