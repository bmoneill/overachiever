"""Deletion of guides and everything that belongs to them."""

from __future__ import annotations

from flask import abort

from ..models import db
from ..models.guide import Guide
from ..models.guide_rating import GuideRating
from ..models.guide_report import GuideReport
from .transactions import lock_database


def delete_guide(guide_id: int) -> None:
    """
    Delete a guide with its ratings and reports.

    SQLite does not enforce foreign keys here, and can give the ID to another
    guide later.  Rows left behind would then belong to that one.

    The caller is responsible for committing.

    :param guide_id: The guide to delete.
    """
    lock_database()
    for model in (GuideRating, GuideReport):
        model.query.filter_by(guide_id=guide_id).delete()
    Guide.query.filter_by(id=guide_id).delete()


def abort_if_guide_deleted(guide_id: int) -> None:
    """
    Discard all changes and answer with a 404 if a guide no longer exists.

    Call this before saving anything that refers to a guide.  Like
    :func:`~.account_deletion.abort_if_deleted`, it locks the database until
    the commit, and needs changes that have not been flushed yet.

    :param guide_id: The guide that the changes refer to.
    """
    with db.session.no_autoflush:
        lock_database()
        exists = Guide.query.filter_by(id=guide_id).count()
    if not exists:
        db.session.rollback()
        abort(404, "This guide has been deleted.")
