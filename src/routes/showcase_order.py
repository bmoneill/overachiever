"""Route for reordering the items of a profile showcase."""

from flask import abort, request
from flask_login import current_user, login_required

from .. import app
from ..helpers.showcase_order import PIN_MODELS, reorder


@app.route("/showcase/reorder", methods=["POST"])
@login_required
def showcase_reorder() -> tuple[str, int]:
    """
    Store the order of the current user's pinned games or achievements.

    The form holds ``kind`` (``games`` or ``achievements``) and one ``order``
    field with the ID of each pin, first to last.  Responds with 409 if these
    are not the pins the user has, for example because another tab changed
    them.
    """
    model = PIN_MODELS.get(request.form.get("kind", ""))
    if model is None:
        abort(400)
    try:
        pin_ids = [int(value) for value in request.form.getlist("order")]
    except ValueError:
        abort(400)

    if not reorder(model, current_user.id, pin_ids):
        abort(409)
    return "", 204
