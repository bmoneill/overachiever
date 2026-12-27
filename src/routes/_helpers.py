"""Shared route helpers and constants."""

from flask import abort, flash, redirect, url_for

from .. import login_manager
from ..config import env_flag
from ..helpers import login_sessions
from ..helpers.platform import PLATFORM_NAME_MAP
from ..models.title import Title
from ..models.user import User

ALLOW_REGISTRATION: bool = env_flag("ALLOW_REGISTRATION", default=False)

# The largest ID that fits into the database.
MAX_ID: int = 2**63 - 1


def get_platform_or_abort(platform: str, redirect_to: str = "my_games") -> int:
    """Return the platform with the given name, or abort with a 404 if not found."""
    if platform not in PLATFORM_NAME_MAP:
        flash("Platform not found.", "error")
        abort(redirect(url_for(redirect_to)))
    return PLATFORM_NAME_MAP[platform]


def get_user_or_abort(username: str, redirect_to: str = "my_games") -> User:
    """Return the user with the given username, or abort with a 404 if not found."""
    user = get_user_by_username(username)
    if user is None:
        flash("User not found.", "error")
        abort(redirect(url_for(redirect_to)))
    return user


def get_title_or_abort(platform_id: int, title_id: str) -> Title:
    """Return the title with the given platform ID, or abort if not found."""
    title = Title.find_by_platform(platform_id, title_id)
    if title is None:
        flash("Game not found.", "error")
        abort(redirect(url_for("all_games")))
    return title


@login_manager.user_loader
def load_user(token: str) -> User | None:
    """Load the user of a login that is still valid, for Flask-Login."""
    return login_sessions.load(token)


def get_user_by_username(username: str) -> User | None:
    """Look up a user by username. Returns a User or None."""
    return User.query.filter_by(username=username).first()
