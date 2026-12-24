"""Fill in missing titles and descriptions on existing guides."""

import logging
from collections.abc import Callable
from dataclasses import dataclass

from ..models import db
from ..models.guide import Guide
from .url_validation import is_http_url

logger = logging.getLogger(__name__)

MetadataFetcher = Callable[[str], tuple[str | None, str | None]]


@dataclass
class BackfillResult:
    """Counts describing the outcome of a backfill run."""

    updated: int = 0
    unchanged: int = 0
    skipped: int = 0


def backfill_guide_metadata(
    fetch: MetadataFetcher, dry_run: bool = False
) -> BackfillResult:
    """Load the URL of each guide lacking a title or description.

    Only empty fields are filled; existing values are never overwritten.
    Each guide is committed as it is updated, so an interrupted run keeps
    its progress. Must be called inside an application context.

    Args:
        fetch: Returns the (title, description) found at a URL.
        dry_run: Report what would change without writing to the database.

    Returns:
        The number of guides updated (or that would be), left unchanged
        because nothing new was found, and skipped for not being http(s).
    """
    result = BackfillResult()
    guides = (
        Guide.query.filter(
            db.or_(
                Guide.title.is_(None),
                Guide.title == "",
                Guide.description.is_(None),
                Guide.description == "",
            )
        )
        .order_by(Guide.id)
        .all()
    )

    for guide in guides:
        if not is_http_url(guide.url):
            logger.warning(
                "Guide %s: skipped, not an http(s) URL: %r",
                guide.id,
                guide.url,
            )
            result.skipped += 1
            continue

        title, description = fetch(guide.url)
        changes: dict[str, str] = {}
        if title and not guide.title:
            changes["title"] = title
        if description and not guide.description:
            changes["description"] = description

        if not changes:
            logger.info("Guide %s: nothing new at %s", guide.id, guide.url)
            result.unchanged += 1
            continue

        logger.info("Guide %s: %s", guide.id, changes)
        result.updated += 1
        if not dry_run:
            for field, value in changes.items():
                setattr(guide, field, value)
            db.session.commit()

    return result
