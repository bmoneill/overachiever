"""Helpers shared by the routes for guides."""

from __future__ import annotations

from flask import flash, redirect, request, url_for
from flask_login import current_user
from werkzeug.wrappers import Response

from ..helpers.guide_submission import submit_guide
from ..models.achievement import Achievement
from ..models.guide import Guide
from ..models.title import Title


def handle_guide_form(
    page_url: str, title: Title, achievement: Achievement | None = None
) -> Response | Guide:
    """
    Save the guide that was submitted on a page.

    :param page_url: The page with the form.
    :param title: The game that the page is about.
    :param achievement: The achievement that the page is about, if any.
    :return: Where to send the user next, or a guide with what they entered.
        In that case it was refused, and the form is shown again.
    """
    if not current_user.is_authenticated:
        flash("You must be logged in to submit a guide.", "error")
        return redirect(url_for("login"))

    guide = Guide(
        url=request.form.get("url", "").strip(),
        note=request.form.get("note", "").strip() or None,
    )
    refusal = submit_guide(guide, current_user.id, title, achievement)
    if refusal:
        flash(refusal, "error")
        return guide

    flash("Guide submitted!", "success")
    return redirect(page_url)
