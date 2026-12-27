"""User profile routes."""

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from .. import app
from ..api.profile import ProfileAPIError
from ..api.psn import PSNProfileAPI
from ..api.steam import SteamProfileAPI
from ..api.sync import resolve_xbox_icon_fallbacks
from ..api.xbox import XboxProfileAPI
from ..helpers.account_deletion import abort_if_deleted
from ..helpers.platform import PLATFORM_ID_MAP
from ..helpers.transactions import save
from ..models import db
from ..models.achievement import Achievement
from ..models.pinned_achievement import PinnedAchievement
from ..models.pinned_game import PinnedGame
from ..models.user_achievement import UserAchievement
from ..models.user_follow import UserFollow
from ..models.user_title import UserTitle
from ._helpers import get_user_or_abort


@app.route("/profile/<username>")
def profile(username: str):
    """Public-facing user profile page."""
    target_user = get_user_or_abort(username)

    xbox_profile = None
    steam_profile = None
    psn_profile = None

    if target_user.display_gamertags:
        if target_user.xuid:
            try:
                api = XboxProfileAPI()
                xbox_profile = api.get_user_profile(target_user.xuid)
            except ProfileAPIError:
                pass

        if target_user.steam_id:
            try:
                api = SteamProfileAPI()
                steam_profile = api.get_user_profile(target_user.steam_id)
            except ProfileAPIError:
                pass

        if target_user.psn_id:
            try:
                psn_profile = PSNProfileAPI().get_user_profile(
                    target_user.psn_id
                )
            except ProfileAPIError:
                pass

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

    pinned_games = (
        PinnedGame.query.filter_by(user_id=target_user.id)
        .order_by(PinnedGame.id)
        .all()
    )

    # Attach current_achievements from UserTitle so templates can use
    # game.current_achievements directly.  total_achievements lives on
    # Title and is accessed via game.title.total_achievements.
    for pg in pinned_games:
        ut = UserTitle.query.filter_by(
            user_id=target_user.id, title_id=pg.title_id
        ).first()
        # The progress is None if the platform did not report it.
        pg.current_achievements = (ut and ut.current_achievements) or 0

    recent_achievements = (
        UserAchievement.query.join(
            Achievement, UserAchievement.achievement_id == Achievement.id
        )
        .filter(UserAchievement.user_id == target_user.id)
        .order_by(UserAchievement.time_unlocked.desc())
        .limit(5)
        .all()
    )

    # Fill in missing Xbox achievement icons using Steam equivalents.
    resolve_xbox_icon_fallbacks([ua.achievement for ua in recent_achievements])

    pinned_achievements = (
        PinnedAchievement.query.filter_by(user_id=target_user.id)
        .order_by(PinnedAchievement.id)
        .all()
    )

    # Achievements can be pinned without having been unlocked.
    unlocked_ids = {
        achievement_id
        for (achievement_id,) in UserAchievement.query.with_entities(
            UserAchievement.achievement_id
        ).filter(
            UserAchievement.user_id == target_user.id,
            UserAchievement.achievement_id.in_(
                [pin.achievement_id for pin in pinned_achievements]
            ),
        )
    }
    for pin in pinned_achievements:
        pin.description = (
            pin.achievement.description
            if pin.achievement_id in unlocked_ids
            else pin.achievement.description_when_locked
        )

    achievement_count = target_user.achievement_count or 0

    return render_template(
        "profile.html",
        target_user=target_user,
        xbox_profile=xbox_profile,
        steam_profile=steam_profile,
        psn_profile=psn_profile,
        is_own_profile=is_own_profile,
        pinned_games=pinned_games,
        pinned_achievements=pinned_achievements,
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

    if request.method == "POST":
        bio = request.form.get("bio", "").strip()
        display_gamertags = request.form.get("display_gamertags") == "on"

        current_user.bio = bio or None
        current_user.display_gamertags = display_gamertags
        db.session.commit()

        flash("Profile updated!", "success")
        return redirect(url_for("profile", username=username))

    return render_template(
        "profile_edit.html",
        target_user=target_user,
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
