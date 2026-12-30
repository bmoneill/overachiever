"""
Rules for new passwords.

They do not apply to logging in, so that older accounts with a shorter password
keep working.
"""

MIN_PASSWORD_LENGTH: int = 8
PASSWORD_RULES: str = (
    f"Passwords must be at least {MIN_PASSWORD_LENGTH} characters long."
)


def is_valid_password(password: str) -> bool:
    """Return whether ``password`` may be chosen as a new password."""
    return len(password) >= MIN_PASSWORD_LENGTH
