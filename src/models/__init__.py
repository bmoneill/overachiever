"""
Database models for the application.
"""

from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


from .account_token import AccountToken  # noqa: E402, F401
from .achievement import Achievement  # noqa: E402, F401
from .cached_response import CachedResponse  # noqa: E402, F401
from .email_verification_token import EmailVerificationToken  # noqa: E402, F401
from .guide import Guide  # noqa: E402, F401
from .guide_rating import GuideRating  # noqa: E402, F401
from .guide_report import GuideReport  # noqa: E402, F401
from .login_session import LoginSession  # noqa: E402, F401
from .pinned_achievement import PinnedAchievement  # noqa: E402, F401
from .pinned_game import PinnedGame  # noqa: E402, F401
from .platform_profile import PlatformProfile  # noqa: E402, F401
from .profile_fetch import ProfileFetch  # noqa: E402, F401
from .rate_limit_counter import RateLimitCounter  # noqa: E402, F401
from .title import Title  # noqa: E402, F401
from .user import User  # noqa: E402, F401
from .user_achievement import UserAchievement  # noqa: E402, F401
from .user_follow import UserFollow  # noqa: E402, F401
from .user_title import UserTitle  # noqa: E402, F401
from .xbox360icon import Xbox360Icon  # noqa: E402, F401
