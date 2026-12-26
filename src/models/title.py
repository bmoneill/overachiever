"""Title model representing a game title on a specific platform."""

from . import db


class Title(db.Model):
    """A game title on a specific platform.

    Each title is uniquely identified by its platform and the
    platform-specific title ID (e.g. Xbox title ID or Steam app ID).

    Attributes:
        id: Primary key.
        name: Display name of the title / game.
        platform: Platform identifier (see :mod:`src.api.platform`).
        platform_title_id: The platform-specific title identifier string.
        image_url: Optional URL to the title's cover or header image.
        media_type: Platform-specific media type string
            (e.g. ``"Xbox360Game"``).  ``None`` when unknown.
        total_achievements: Total number of achievements defined for this
            title.  Populated during achievement sync.
    """

    __tablename__ = "titles"

    id: int = db.Column(db.Integer, primary_key=True)
    name: str = db.Column(db.String, nullable=False)
    platform: int = db.Column(db.Integer, nullable=False)
    platform_title_id: str = db.Column(db.String, nullable=False)
    image_url: str | None = db.Column(db.String, nullable=True)
    media_type: str | None = db.Column(db.String, default=None)
    total_achievements: int = db.Column(db.Integer, default=0)

    achievements = db.relationship(
        "Achievement",
        back_populates="title",
        lazy="dynamic",
    )

    __table_args__ = (
        db.UniqueConstraint(
            "platform",
            "platform_title_id",
            name="uq_title_platform_identity",
        ),
    )

    @classmethod
    def find_by_platform(cls, platform_id: int, platform_title_id: int):
        """Find a title by its platform and platform title ID."""
        return cls.query.filter_by(
            platform=platform_id, platform_title_id=platform_title_id
        ).first()

    def raise_total(self, total: int | None) -> None:
        """Set the number of achievements, unless a larger one is known.

        The platforms do not report it reliably.  Depending on the request it
        can be missing, 0, or not include achievements added later.
        """
        if total and total > (self.total_achievements or 0):
            self.total_achievements = total

    def __repr__(self) -> str:
        """Return a developer-friendly representation."""
        return (
            f"<Title id={self.id} name={self.name!r} "
            f"platform={self.platform} "
            f"platform_title_id={self.platform_title_id!r}>"
        )
