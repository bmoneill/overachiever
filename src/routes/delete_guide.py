"""Route for deleting one's own guides."""

from __future__ import annotations

from flask import flash, redirect, request
from flask_login import current_user, login_required
from werkzeug.wrappers import Response

from .. import app
from ..helpers import guide_deletion
from ..helpers.csrf import csrf_required
from ..models import db
from ..models.guide import Guide
from ._guide_helpers import page_after_action
from ._helpers import MAX_ID


@app.route(
    f"/guide/<int(max={MAX_ID}):guide_id>/delete", methods=["GET", "POST"]
)
@login_required
@csrf_required("index")
def delete_guide(guide_id: int) -> Response:
    """
    Delete a guide that the current user has submitted.

    The form is part of the pages with guides, which a ``GET`` leads to.

    :param guide_id: Primary key of the guide.
    """
    guide = db.session.get(Guide, guide_id)
    page = page_after_action(guide)
    if request.method == "GET":
        return redirect(page)

    if guide is None:
        flash("This guide has already been deleted.", "error")
    elif guide.user_id != current_user.id:
        flash("You can only delete your own guides.", "error")
    else:
        guide_deletion.delete_guide(guide_id)
        db.session.commit()
        flash("Guide deleted.", "success")
    return redirect(page)
