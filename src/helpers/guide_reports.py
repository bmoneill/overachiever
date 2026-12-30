"""Reports of guides that should be removed."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import joinedload

from ..models import db
from ..models.guide import Guide
from ..models.guide_report import GuideReport
from .account_deletion import abort_if_deleted
from .guide_deletion import abort_if_guide_deleted
from .rate_limit import allow
from .transactions import save

REPORTS_PER_HOUR: int = 20


@dataclass(frozen=True)
class ReportedGuide:
    """A guide, how many users reported it, and when one last did."""

    guide: Guide
    reports: int
    last_reported: str


def report_guide(guide: Guide, user_id: int) -> str | None:
    """
    Save that a user wants a guide to be removed.

    :param guide: The guide to report.
    :param user_id: The user who reports it.
    :return: Why the report was refused, or None if it was saved.
    """
    if guide.user_id == user_id:
        return "You can't report your own guide."
    ids = {"guide_id": guide.id, "user_id": user_id}
    if GuideReport.query.filter_by(**ids).first() is not None:
        return "You have already reported this guide."
    if not allow(f"guide-report:{user_id}", REPORTS_PER_HOUR):
        return "You have reported too many guides. Try again in an hour."

    def write() -> None:
        """Report the guide unless that is already the case."""
        if GuideReport.query.filter_by(**ids).first() is None:
            db.session.add(GuideReport(**ids))
            abort_if_deleted(user_id)
            abort_if_guide_deleted(ids["guide_id"])

    save(write)
    return None


def get_reported_guides() -> list[ReportedGuide]:
    """Return all guides that were reported, those with most reports first."""
    reports = db.func.count(GuideReport.id)
    last_reported = db.func.max(GuideReport.created_at)
    rows = (
        db.session.query(Guide, reports, last_reported)
        .join(GuideReport, GuideReport.guide_id == Guide.id)
        .options(joinedload(Guide.user), joinedload(Guide.game))
        .group_by(Guide.id)
        .order_by(reports.desc(), last_reported.desc())
        .all()
    )
    return [ReportedGuide(*row) for row in rows]


def dismiss_reports(guide_id: int) -> int:
    """
    Delete the reports of a guide that can stay.

    The caller is responsible for committing.

    :param guide_id: The guide that was reported.
    :return: How many reports there were.
    """
    return GuideReport.query.filter_by(guide_id=guide_id).delete()
