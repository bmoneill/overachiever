"""Routes for linking and unlinking a PlayStation Network account."""

from flask import flash, redirect, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError
from werkzeug.wrappers import Response

from .. import app
from ..api.profile import ProfileAPIError
from ..api.psn import PSNProfileAPI
from ..helpers.csrf import csrf_required
from ..models import db
from ..models.user import User


@app.route("/settings/psn/link", methods=["POST"])
@login_required
@csrf_required("settings")
def psn_link() -> Response:
    """Link a PSN account by online ID, storing its permanent account ID."""
    online_id = request.form.get("online_id", "").strip()
    if not online_id:
        flash("Please enter a PSN online ID.", "error")
        return redirect(url_for("settings"))

    if current_user.psn_id:
        flash("Your PSN account is already linked.", "error")
        return redirect(url_for("settings"))

    try:
        account_id = PSNProfileAPI().resolve_online_id(online_id)
    except ProfileAPIError as exc:
        flash(f"Could not link PSN account: {exc}", "error")
        return redirect(url_for("settings"))

    existing = User.query.filter(
        User.psn_id == account_id, User.id != current_user.id
    ).first()
    if existing:
        flash("This PSN account is already linked to another user.", "error")
        return redirect(url_for("settings"))

    current_user.psn_id = account_id
    try:
        db.session.commit()
    except IntegrityError:
        # Someone else linked the same account after the check above.
        db.session.rollback()
        flash("This PSN account is already linked to another user.", "error")
        return redirect(url_for("settings"))

    flash("PSN account linked successfully!", "success")
    return redirect(url_for("settings"))


@app.route("/settings/psn/unlink", methods=["POST"])
@login_required
@csrf_required("settings")
def psn_unlink() -> Response:
    """Unlink the user's PSN account (set psn_id to NULL)."""
    current_user.psn_id = None
    db.session.commit()
    flash("PSN account unlinked.", "success")
    return redirect(url_for("settings"))
