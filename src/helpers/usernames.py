"""
Rules for the usernames of new accounts.

Usernames appear in emails sent to addresses that are not verified yet.  The
allowed characters therefore rule out markup, and also dots and slashes, since
mail clients turn anything that looks like a domain into a link.
"""

import re

MAX_USERNAME_LENGTH: int = 30
USERNAME_RULES: str = (
    "Usernames can be up to 30 characters long and contain letters (a-z), "
    "digits, hyphens and underscores."
)

_USERNAME = re.compile(rf"[A-Za-z0-9_-]{{1,{MAX_USERNAME_LENGTH}}}")


def is_valid_username(username: str) -> bool:
    """Return whether ``username`` may be used for a new account."""
    return _USERNAME.fullmatch(username) is not None
