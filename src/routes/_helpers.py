"""Shared route helpers and constants."""

from flask import abort

from .. import login_manager
from ..config import env_flag
from ..helpers import login_sessions
from ..helpers.platform import PLATFORM_NAME_MAP
from ..models.title import Title
from ..models.user import User

ALLOW_REGISTRATION: bool = env_flag("ALLOW_REGISTRATION", default=False)

# The largest ID that fits into the database.
MAX_ID: int = 2**63 - 1


def get_platform_or_abort(platform: str) -> int:
    """Return the platform with the given name, or abort with a 404 if not found."""
    if platform not in PLATFORM_NAME_MAP:
        abort(404, "There is no such platform.")
    return PLATFORM_NAME_MAP[platform]


def get_user_or_abort(username: str) -> User:
    """Return the user with the given username, or abort with a 404 if not found."""
    user = get_user_by_username(username)
    if user is None:
        abort(404, "There is no player with this name.")
    return user


def get_title_or_abort(platform_id: int, title_id: str) -> Title:
    """Return a title by its platform and ID, or abort with a 404."""
    title = Title.find_by_platform(platform_id, title_id)
    if title is None:
        abort(404, "This game was not found.")
    return title


@login_manager.user_loader
def load_user(token: str) -> User | None:
    """Load the user of a login that is still valid, for Flask-Login."""
    return login_sessions.load(token)


def get_user_by_username(username: str) -> User | None:
    """Look up a user by username. Returns a User or None."""
    return User.query.filter_by(username=username).first()
