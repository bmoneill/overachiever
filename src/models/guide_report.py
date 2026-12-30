"""
GuideReport model representing a user's request to remove a guide.
"""

from __future__ import annotations

from . import db


class GuideReport(db.Model):
    """
    Represents a user reporting a guide, for example because it is spam.

    Each user can report a guide once.  Whoever runs the site can list the
    reports with ``scripts.moderate_guides``.
    """

    __tablename__ = "guide_reports"
    __table_args__ = (
        db.UniqueConstraint("guide_id", "user_id", name="uq_guide_report_user"),
    )

    id = db.Column(db.Integer, primary_key=True)
    guide_id = db.Column(db.Integer, db.ForeignKey("guides.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(
        db.String, server_default=db.func.current_timestamp()
    )
