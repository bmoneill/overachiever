"""Submission of guides, which several pages have a form for."""

from __future__ import annotations

from ..models import db
from ..models.achievement import Achievement
from ..models.guide import Guide
from ..models.title import Title
from .account_deletion import abort_if_deleted
from .combined_achievements import find_combined
from .combined_games import guides_of
from .guide_metadata import fetch_url_metadata
from .rate_limit import allow
from .transactions import lock_database
from .url_validation import is_http_url

GUIDES_PER_HOUR: int = 20


def _invalid(guide: Guide) -> str | None:
    """Return what is wrong with the link or note, or None if nothing is."""
    if not guide.url:
        return "Please provide a URL."
    if not is_http_url(guide.url):
        return "Please provide a valid http or https URL."
    if len(guide.url) > Guide.MAX_URL_LENGTH:
        return (
            f"The URL can't be longer than {Guide.MAX_URL_LENGTH} characters."
        )
    if len(guide.note or "") > Guide.MAX_NOTE_LENGTH:
        return (
            f"Your note can't be longer than {Guide.MAX_NOTE_LENGTH} "
            "characters."
        )
    return None


def _duplicate(
    url: str, title: Title, achievement: Achievement | None
) -> str | None:
    """
    Return a message if the link is already there, or None if it is not.

    This includes guides for the same game or achievement on other platforms,
    since they are shown together.
    """
    titles = title.game_titles()
    if achievement is None:
        same = guides_of(titles) & Guide.achievement_id.is_(None)
    else:
        same = Guide.achievement_id.in_(find_combined(achievement, titles).ids)
    if Guide.query.filter(Guide.url == url, same).first() is None:
        return None
    return (
        "A guide with that URL has already been submitted for this "
        f"{'game' if achievement is None else 'achievement'}."
    )


def _cut(text: str | None, length: int) -> str | None:
    """Return at most ``length`` characters of ``text``."""
    if text is None or len(text) <= length:
        return text
    return text[: length - 1].rstrip() + "…"


def submit_guide(
    guide: Guide,
    user_id: int,
    title: Title,
    achievement: Achievement | None = None,
) -> str | None:
    """
    Save a guide, unless something is wrong with it.

    This waits for another website, so the database is not locked until then.

    :param guide: The new guide, with only the link and note filled in.
    :param user_id: The user who submits it.
    :param title: The game it is for.
    :param achievement: The achievement of that game it is for, if any.
    :return: Why the guide was refused, or None if it was saved.
    """
    refusal = _invalid(guide) or _duplicate(guide.url, title, achievement)
    if refusal:
        return refusal
    if not allow(f"guide:{user_id}", GUIDES_PER_HOUR):
        return "You have submitted too many guides. Try again in an hour."

    page_title, description = fetch_url_metadata(guide.url)
    guide.title = _cut(page_title, Guide.MAX_TITLE_LENGTH)
    guide.description = _cut(description, Guide.MAX_DESCRIPTION_LENGTH)
    guide.platform_id = title.platform
    guide.title_id = title.platform_title_id
    guide.achievement_id = achievement.id if achievement else None
    guide.user_id = user_id

    # The same guide can have been saved while its page was fetched, for
    # example because of a double click.
    lock_database()
    refusal = _duplicate(guide.url, title, achievement)
    if refusal:
        db.session.rollback()
        return refusal
    db.session.add(guide)
    abort_if_deleted(user_id)
    db.session.commit()
    return None
