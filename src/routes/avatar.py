"""Route for choosing the profile picture."""

from flask import flash, redirect, request, url_for
from flask_login import current_user, login_required
from werkzeug.wrappers import Response

from .. import app
from ..helpers.avatars import set_avatar
from ..helpers.csrf import csrf_required
from ..helpers.platform import PLATFORM_NAME_MAP


@app.route("/profile-picture", methods=["GET", "POST"])
@login_required
@csrf_required("profile_picture")
def profile_picture() -> Response:
    """
    Use the picture of a linked account as the profile picture.

    The form is part of the profile editing page, which a ``GET`` leads to.
    """
    edit_page = url_for("profile_edit", username=current_user.username)
    if request.method == "GET":
        return redirect(edit_page)

    # An empty value means no picture.
    slug = request.form.get("platform")
    if slug != "" and slug not in PLATFORM_NAME_MAP:
        flash("Please choose one of the offered pictures.", "error")
    elif set_avatar(current_user, PLATFORM_NAME_MAP.get(slug)):
        flash("Profile picture updated!", "success")
    else:
        flash("No picture of that account is available.", "error")
    return redirect(edit_page)
