"""CachedResponse model storing recent answers of the platform APIs."""

from __future__ import annotations

from . import db


class CachedResponse(db.Model):
    """
    Answer to one API request, kept until it expires.

    The responses live in the database so that all worker processes share them.
    See :mod:`src.api.response_cache`, which maintains the rows.

    Attributes:
        key: Hash that identifies the request.
        stored_at: Unix time at which the response was received.
        expires_at: Unix time from which on the response is not used anymore.
        status_code: HTTP status.  ``None`` if there was no response at all.
        body: Compressed body.  ``None`` if there was no response at all.
    """

    __tablename__ = "cached_responses"

    key: str = db.Column(db.String, primary_key=True)
    stored_at: float = db.Column(db.Float, nullable=False, index=True)
    expires_at: float = db.Column(db.Float, nullable=False, index=True)
    status_code: int | None = db.Column(db.Integer)
    body: bytes | None = db.Column(db.LargeBinary)
