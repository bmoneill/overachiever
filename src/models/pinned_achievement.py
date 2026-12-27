"""PinnedAchievement model representing an achievement pinned by a user."""

from . import db


class PinnedAchievement(db.Model):
    """Represents an achievement pinned to a user's profile showcase.

    Links a :class:`~src.models.user.User` to an
    :class:`~src.models.achievement.Achievement` via foreign keys,
    keeping the data normalised rather than duplicating achievement
    metadata.

    Attributes:
        id: Primary key.
        user_id: Foreign key to ``users.id``.
        achievement_id: Foreign key to ``achievements.id``.
        position: Place in the showcase list, or ``None`` if pinned after
            the list was last reordered.
    """

    __tablename__ = "pinned_achievements"

    id: int = db.Column(db.Integer, primary_key=True)
    user_id: int = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=False
    )
    achievement_id: int = db.Column(
        db.Integer, db.ForeignKey("achievements.id"), nullable=False
    )
    position: int | None = db.Column(db.Integer)

    user = db.relationship(
        "User", backref=db.backref("pinned_achievements", lazy="dynamic")
    )
    achievement = db.relationship(
        "Achievement", backref=db.backref("pinned_by", lazy="dynamic")
    )
