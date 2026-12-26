"""Mark stored Steam achievements as hidden where that is missing."""

import logging
from collections.abc import Callable
from dataclasses import dataclass

from ..api.achievement_api import AchievementAPIError
from ..models import db
from ..models.achievement import Achievement
from ..models.title import Title
from .platform import PLATFORM_STEAM

logger = logging.getLogger(__name__)

HiddenFetcher = Callable[[str], set[str]]


@dataclass
class HiddenBackfillResult:
    """Counts describing the outcome of a backfill run."""

    updated: int = 0
    failed_titles: int = 0


def backfill_hidden_achievements(
    fetch: HiddenFetcher, dry_run: bool = False
) -> HiddenBackfillResult:
    """Set ``locked_description`` on hidden achievements which lack it.

    Each game is committed as it is updated, so an interrupted run keeps its
    progress. Must be called inside an application context.

    Args:
        fetch: Returns the IDs of the hidden achievements of a Steam app.
        dry_run: Report what would change without writing to the database.

    Returns:
        The number of achievements updated (or that would be), and of games
        whose achievements could not be fetched.
    """
    result = HiddenBackfillResult()
    unmarked = db.or_(
        Achievement.locked_description.is_(None),
        Achievement.locked_description == "",
    )
    titles = (
        Title.query.join(Achievement)
        .filter(Title.platform == PLATFORM_STEAM, unmarked)
        .distinct()
        .order_by(Title.id)
        .all()
    )

    for title in titles:
        try:
            hidden = fetch(title.platform_title_id)
        except AchievementAPIError as exc:
            logger.warning("%s: %s", title.name, exc)
            result.failed_titles += 1
            continue

        achievements = Achievement.query.filter(
            Achievement.title_id == title.id,
            Achievement.achievement_id.in_(hidden),
            unmarked,
        ).all()
        if not achievements:
            continue

        logger.info("%s: %d hidden", title.name, len(achievements))
        result.updated += len(achievements)
        if not dry_run:
            for achievement in achievements:
                achievement.locked_description = "Hidden achievement."
            db.session.commit()

    return result
