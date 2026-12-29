"""User profile routes."""

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from .. import app
from ..api.sync import resolve_xbox_icon_fallbacks
from ..helpers.account_deletion import abort_if_deleted
from ..helpers.avatars import get_avatar_choices, get_avatar_url
from ..helpers.bio import MAX_BIO_LENGTH, normalise_bio
from ..helpers.platform import (
    PLATFORM_ID_MAP,
    PLATFORM_PSN,
    PLATFORM_STEAM,
    PLATFORM_XBOX,
)
from ..helpers.platform_profiles import get_profile
from ..helpers.showcase import get_pinned_achievements, get_pinned_games
from ..helpers.transactions import save
from ..models import db
from ..models.achievement import Achievement
from ..models.user_achievement import UserAchievement
from ..models.user_follow import UserFollow
from ._helpers import get_user_or_abort


@app.route("/profile/<username>")
def profile(username: str):
    """Public-facing user profile page."""
    target_user = get_user_or_abort(username)

    xbox_profile = None
    steam_profile = None
    psn_profile = None

    if target_user.display_gamertags:
        xbox_profile = get_profile(target_user, PLATFORM_XBOX)
        steam_profile = get_profile(target_user, PLATFORM_STEAM)
        psn_profile = get_profile(target_user, PLATFORM_PSN)

    is_own_profile = (
        current_user.is_authenticated and current_user.id == target_user.id
    )

    follower_count = UserFollow.query.filter_by(
        followed_id=target_user.id
    ).count()
    following_count = UserFollow.query.filter_by(
        follower_id=target_user.id
    ).count()
    is_following = False
    if current_user.is_authenticated and not is_own_profile:
        is_following = (
            UserFollow.query.filter_by(
                follower_id=current_user.id, followed_id=target_user.id
            ).first()
            is not None
        )

    recent_achievements = (
        UserAchievement.query.join(
            Achievement, UserAchievement.achievement_id == Achievement.id
        )
        .filter(UserAchievement.user_id == target_user.id)
        # Unlocks without a known time come last.
        .order_by(
            UserAchievement.time_unlocked.desc().nulls_last(),
            UserAchievement.id.desc(),
        )
        .limit(5)
        .all()
    )

    # Fill in missing Xbox achievement icons using Steam equivalents.
    resolve_xbox_icon_fallbacks([ua.achievement for ua in recent_achievements])

    achievement_count = target_user.achievement_count or 0

    return render_template(
        "profile.html",
        target_user=target_user,
        avatar_url=get_avatar_url(target_user),
        xbox_profile=xbox_profile,
        steam_profile=steam_profile,
        psn_profile=psn_profile,
        is_own_profile=is_own_profile,
        pinned_games=get_pinned_games(target_user),
        pinned_achievements=get_pinned_achievements(target_user),
        achievement_count=achievement_count,
        recent_achievements=recent_achievements,
        platform_slugs=PLATFORM_ID_MAP,
        follower_count=follower_count,
        following_count=following_count,
        is_following=is_following,
    )


@app.route("/profile/<username>/edit", methods=["GET", "POST"])
@login_required
def profile_edit(username: str):
    """Allow the authenticated user to edit their own profile."""
    target_user = get_user_or_abort(username)

    if current_user.id != target_user.id:
        flash("You can only edit your own profile.", "error")
        return redirect(url_for("profile", username=username))

    bio = target_user.bio or ""
    display_gamertags = target_user.display_gamertags

    if request.method == "POST":
        bio = normalise_bio(request.form.get("bio", ""))
        display_gamertags = request.form.get("display_gamertags") == "on"

        if len(bio) <= MAX_BIO_LENGTH:
            current_user.bio = bio or None
            current_user.display_gamertags = display_gamertags
            db.session.commit()

            flash("Profile updated!", "success")
            return redirect(url_for("profile", username=username))

        # The form is shown again with what was entered, so nothing is lost.
        flash(
            f"Your bio can't be longer than {MAX_BIO_LENGTH} characters.",
            "error",
        )

    return render_template(
        "profile_edit.html",
        target_user=target_user,
        bio=bio,
        max_bio_length=MAX_BIO_LENGTH,
        display_gamertags=display_gamertags,
        avatar_choices=get_avatar_choices(current_user),
        platform_slugs=PLATFORM_ID_MAP,
        pinned_games=get_pinned_games(target_user),
        pinned_achievements=get_pinned_achievements(target_user),
    )


@app.route("/profile/<username>/follow", methods=["POST"])
@login_required
def follow_user(username: str):
    """Follow another user."""
    target_user = get_user_or_abort(username)

    if current_user.id == target_user.id:
        flash("You cannot follow yourself.", "error")
        return redirect(url_for("profile", username=username))

    ids = {"follower_id": current_user.id, "followed_id": target_user.id}

    def write() -> None:
        """Follow the user unless that is already the case."""
        if UserFollow.query.filter_by(**ids).first() is None:
            db.session.add(UserFollow(**ids))
            abort_if_deleted(*ids.values())

    save(write)

    return redirect(url_for("profile", username=username))


@app.route("/profile/<username>/unfollow", methods=["POST"])
@login_required
def unfollow_user(username: str):
    """Unfollow a user."""
    target_user = get_user_or_abort(username)

    existing = UserFollow.query.filter_by(
        follower_id=current_user.id, followed_id=target_user.id
    ).first()
    if existing:
        db.session.delete(existing)
        db.session.commit()

    return redirect(url_for("profile", username=username))
