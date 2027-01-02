"""Title model representing a game title on a specific platform."""

from __future__ import annotations

from sqlalchemy.ext.hybrid import hybrid_property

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
        no_achievements: Whether the platform reports that the game has no
            achievements at all.  A total of 0 alone does not mean that.
        combined_into_id: The title of the same game on another platform that
            this one is shown under.  ``None`` if it is shown on its own.  It
            always refers to a title for which this is ``None``.
        matched_manually: Whether someone decided which game this title
            belongs to.  It is then neither combined with another game nor
            separated from its own automatically.
    """

    __tablename__ = "titles"

    id: int = db.Column(db.Integer, primary_key=True)
    name: str = db.Column(db.String, nullable=False)
    platform: int = db.Column(db.Integer, nullable=False)
    platform_title_id: str = db.Column(db.String, nullable=False)
    image_url: str | None = db.Column(db.String, nullable=True)
    media_type: str | None = db.Column(db.String, default=None)
    total_achievements: int = db.Column(db.Integer, default=0)
    no_achievements: bool = db.Column(
        db.Boolean, nullable=False, default=False, server_default=db.false()
    )
    combined_into_id: int | None = db.Column(
        db.Integer, db.ForeignKey("titles.id"), default=None
    )
    matched_manually: bool = db.Column(
        db.Boolean, nullable=False, default=False, server_default=db.false()
    )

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

    @hybrid_property
    def game_id(self) -> int:
        """ID shared by all titles that were combined into the same game."""
        return self.combined_into_id or self.id

    @game_id.inplace.expression
    @classmethod
    def _game_id_expression(cls):
        """Return the SQL equivalent of :attr:`game_id`."""
        return db.func.coalesce(cls.combined_into_id, cls.id)

    def game_titles(self) -> list[Title]:
        """Return all titles of this game, starting with the main one.

        A sync may have changed the game since this title was loaded.  The
        game is therefore looked up by the same query, so that this title is
        always included, and titles that were loaded before are updated.
        """
        game_id = (
            db.select(Title.game_id)
            .where(Title.id == self.id)
            .scalar_subquery()
        )
        return (
            Title.query.filter(
                db.or_(Title.id == game_id, Title.combined_into_id == game_id)
            )
            .order_by(Title.combined_into_id.isnot(None), Title.id)
            .populate_existing()
            .all()
        )

    def raise_total(self, total: int | None) -> None:
        """Set the number of achievements, unless a larger one is known.

        The platforms do not report it reliably.  Depending on the request it
        can be missing, 0, or not include achievements added later.
        """
        if total and total > (self.total_achievements or 0):
            self.total_achievements = total

    def set_total(self, total: int) -> None:
        """Set the number of achievements from a complete list of them.

        Unlike :meth:`raise_total`, this also lowers it, which is needed once
        the platform has removed achievements.
        """
        if total and total != self.total_achievements:
            self.total_achievements = total

    def __repr__(self) -> str:
        """Return a developer-friendly representation."""
        return (
            f"<Title id={self.id} name={self.name!r} "
            f"platform={self.platform} "
            f"platform_title_id={self.platform_title_id!r}>"
        )


# Declared like this so that it can be added to existing databases as well.
COMBINED_INTO_INDEX = db.Index(
    "ix_titles_combined_into_id", Title.combined_into_id
)
