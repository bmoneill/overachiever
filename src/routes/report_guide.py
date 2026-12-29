"""Route for reporting guides."""

from __future__ import annotations

from flask import flash, redirect, request
from flask_login import current_user, login_required
from werkzeug.wrappers import Response

from .. import app
from ..helpers import guide_reports
from ..helpers.csrf import csrf_required
from ..models import db
from ..models.guide import Guide
from ._guide_helpers import page_after_action
from ._helpers import MAX_ID


@app.route(
    f"/guide/<int(max={MAX_ID}):guide_id>/report", methods=["GET", "POST"]
)
@login_required
@csrf_required("index")
def report_guide(guide_id: int) -> Response:
    """
    Report a guide to whoever runs the site.

    The form is part of the pages with guides, which a ``GET`` leads to.

    :param guide_id: Primary key of the guide.
    """
    guide = db.session.get(Guide, guide_id)
    page = page_after_action(guide)
    if request.method == "GET":
        return redirect(page)

    if guide is None:
        flash("This guide has already been deleted.", "error")
        return redirect(page)

    refusal = guide_reports.report_guide(guide, current_user.id)
    if refusal:
        flash(refusal, "error")
    else:
        flash("Guide reported. Thank you for letting us know.", "success")
    return redirect(page)
