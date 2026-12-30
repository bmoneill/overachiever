"""
Guide model for the OverAchiever application, representing an achievement guide.
"""

from . import db


class Guide(db.Model):
    """
    Guide model for the OverAchiever application, representing an achievement guide.
    """

    __tablename__ = "guides"

    # Most characters that new guides can have.  Older ones may be longer.
    MAX_URL_LENGTH = 2000
    MAX_TITLE_LENGTH = 200
    MAX_DESCRIPTION_LENGTH = 500
    MAX_NOTE_LENGTH = 100

    id = db.Column(db.Integer, primary_key=True)
    url = db.Column(db.String, nullable=False)
    title = db.Column(db.String, default=None)
    description = db.Column(db.Text, default=None)
    note = db.Column(db.String, default=None)
    platform_id = db.Column(db.Integer, nullable=False)
    title_id = db.Column(db.String, nullable=False)
    achievement_id = db.Column(
        db.Integer, db.ForeignKey("achievements.id"), default=None
    )
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), default=None)
    created_at = db.Column(
        db.String, server_default=db.func.current_timestamp()
    )

    achievement = db.relationship(
        "Achievement", backref=db.backref("guides", lazy="dynamic")
    )
    user = db.relationship("User", backref=db.backref("guides", lazy="dynamic"))
    game = db.relationship(
        "Title",
        primaryjoin="and_(Title.platform == foreign(Guide.platform_id), "
        "Title.platform_title_id == foreign(Guide.title_id))",
        viewonly=True,
    )

    # Convenience properties so templates can use guide.author, guide.game_name, etc.
    @property
    def author(self) -> str | None:
        """
        Returns the username of the guide's author, or None if the guide has no user.
        """
        return self.user.username if self.user else None

    @property
    def game_name(self) -> str | None:
        """
        Returns the name of the game the guide is for. This is the title of the
        achievement, or of the guide itself if it has no achievement. None if the title is
        unknown.
        """
        if self.achievement and self.achievement.title:
            return self.achievement.title.name
        return self.game.name if self.game else None

    @property
    def achievement_name(self) -> str | None:
        """
        Returns the name of the achievement the guide is for, or None if the guide has no
        achievement.
        """
        return self.achievement.achievement_name if self.achievement else None

    @property
    def achievement_description(self) -> str | None:
        """
        Returns the description of the achievement the guide is for, or None if the guide has no
        achievement.
        """
        return self.achievement.description if self.achievement else None
