"""Record that users agreed to the Terms of Service and Privacy Policy."""

from __future__ import annotations

from datetime import datetime, timezone

from ..models.user import User

# The "Last Updated" date of src/static/tos.md and privacy.md.  Change it
# together with those documents.
TERMS_VERSION: str = "2026-12-29"


def record_acceptance(user: User) -> None:
    """
    Store on ``user`` that they agreed to the current documents just now.

    The caller is responsible for committing.

    :param user: The user who agreed.
    """
    # SQLite keeps no time zone, so the time is stored as UTC without one.
    user.terms_accepted_at = datetime.now(timezone.utc).replace(tzinfo=None)
    user.terms_version = TERMS_VERSION
