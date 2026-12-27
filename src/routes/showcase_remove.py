"""Route for removing showcase items without leaving the page."""

from flask import abort, request
from flask_login import current_user, login_required

from .. import app
from ..helpers.showcase_order import PIN_MODELS
from ..models import db
from ._helpers import MAX_ID


@app.route("/showcase/remove", methods=["POST"])
@login_required
def showcase_remove() -> tuple[str, int]:
    """
    Remove one of the current user's pinned games or achievements.

    The form holds ``kind`` (``games`` or ``achievements``) and the ``id`` of
    the pin.  Succeeds as well if the pin is already gone, for example because
    another tab removed it.

    This is for scripts.  Without them, the forms of the remove buttons lead
    to the routes in :mod:`src.routes.showcase`, which answer with a redirect.
    """
    model = PIN_MODELS.get(request.form.get("kind", ""))
    pin_id = request.form.get("id", type=int)
    # A larger number would not fit into the query.
    if model is None or pin_id is None or abs(pin_id) > MAX_ID:
        abort(400)

    model.query.filter_by(id=pin_id, user_id=current_user.id).delete()
    db.session.commit()
    return "", 204
