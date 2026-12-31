"""Achievement model storing canonical achievement definitions."""

from __future__ import annotations

from ..helpers.platform import PLATFORM_ID_MAP, SECRET_WHEN_LOCKED
from . import db


class Achievement(db.Model):
    """Canonical achievement definition synced from platform APIs.

    Each row represents a single achievement for a specific game on a
    specific platform.  Platform-specific metadata (platform ID, native
    title ID, and game name) is accessed via the related
    :class:`~src.models.title.Title` record rather than stored directly
    on this model.
    """

    __tablename__ = "achievements"

    id: int = db.Column(db.Integer, primary_key=True)
    achievement_id: str = db.Column(db.String, nullable=False)
    title_id: int = db.Column(
        db.Integer, db.ForeignKey("titles.id"), nullable=False
    )
    achievement_name: str = db.Column(db.String, nullable=False)
    description: str | None = db.Column(db.Text, default=None)
    locked_description: str | None = db.Column(db.Text, default=None)
    gamerscore: int | None = db.Column(db.Integer, default=None)
    rarity: float | None = db.Column(db.Float, default=None)
    image_url: str | None = db.Column(db.String, default=None)
    # Set if the platform no longer lists it.  The row is kept, since unlocks,
    # pins and guides refer to it.
    removed: bool = db.Column(
        db.Boolean, nullable=False, default=False, server_default=db.false()
    )

    title = db.relationship("Title", back_populates="achievements")

    __table_args__ = (
        db.UniqueConstraint(
            "title_id",
            "achievement_id",
            name="uq_achievement_identity",
        ),
    )

    # ------------------------------------------------------------------
    # Convenience properties proxying through the ``title`` relationship
    # ------------------------------------------------------------------

    @property
    def platform_id(self) -> int | None:
        """Return the platform integer from the related title."""
        if self.title is None:
            return None
        return self.title.platform

    @property
    def platform_title_id(self) -> str | None:
        """Return the platform-native title identifier from the related title."""
        if self.title is None:
            return None
        return self.title.platform_title_id

    @property
    def game_name(self) -> str | None:
        """Return the game name from the related title."""
        if self.title is None:
            return None
        return self.title.name

    @property
    def platform(self) -> str:
        """Return a human-readable platform slug (e.g. ``"xbox"``, ``"steam"``)."""
        pid = self.platform_id
        if pid is None:
            return "unknown"
        return PLATFORM_ID_MAP.get(pid, "unknown")

    # ------------------------------------------------------------------
    # Template-friendly aliases
    # ------------------------------------------------------------------

    @property
    def name(self) -> str:
        """Alias for ``achievement_name``, used by templates."""
        return self.achievement_name

    @name.setter
    def name(self, value: str) -> None:
        self.achievement_name = value

    @property
    def description_when_locked(self) -> str | None:
        """Description to show a user who has not unlocked this.

        ``description`` is shared by everyone, so it holds the real text of
        a secret achievement once any user has unlocked it.
        """
        if self.platform_id in SECRET_WHEN_LOCKED and self.locked_description:
            return self.locked_description
        return self.description or self.locked_description

    @property
    def rarity_percentage(self) -> float | None:
        """Alias for ``rarity``, used by templates."""
        return self.rarity

    @rarity_percentage.setter
    def rarity_percentage(self, value: float | None) -> None:
        self.rarity = value

    # ------------------------------------------------------------------
    # Methods
    # ------------------------------------------------------------------

    @classmethod
    def find_by_platform(
        cls, platform_id: int, platform_title_id: str, achievement_id: str
    ):
        """Find an achievement by its platform, platform title ID, and achievement ID."""
        from . import Title

        return (
            cls.query.join(Title)
            .filter(
                Title.platform == platform_id,
                Title.platform_title_id == str(platform_title_id),
                cls.achievement_id == str(achievement_id),
            )
            .first()
        )
