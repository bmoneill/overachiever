"""
Limits on how often passwords can be tried.

Attempts are counted before the password is checked, so that sending many at
once does not help.  They are limited in three ways:

- One address can only try a few passwords for the same account.
- One address can only try some passwords in total, for any accounts.
- An account only accepts some attempts in total.  This limit is higher, because
  strangers can use it up to keep the owner from logging in.

The window is short for the same reason.  If the address of the client is not
known (see :mod:`src.helpers.client_address`), all clients count as one for the
first limit, and the second does not apply.
"""

from __future__ import annotations

import hashlib

from .client_address import get_client_address
from .rate_limit import allow

WINDOW: int = 15 * 60
MAX_PER_ADDRESS_AND_ACCOUNT: int = 10
MAX_PER_ADDRESS: int = 30
MAX_PER_ACCOUNT: int = 50

TOO_MANY_ATTEMPTS: str = (
    f"Too many attempts. Please try again in {WINDOW // 60} minutes."
)


def _allow_attempt(account: str) -> bool:
    """
    Count an attempt and return whether the password may be checked.

    :param account: Identifies the account and the form.
    """
    address = get_client_address()
    # An address that has reached its limit does not count towards the limit of
    # the account, and can therefore not lock out its owner.
    if address and not allow(
        f"password-address:{address}", MAX_PER_ADDRESS, WINDOW
    ):
        return False
    return allow(
        f"password:{account}:{address or 'unknown'}",
        MAX_PER_ADDRESS_AND_ACCOUNT,
        WINDOW,
    ) and allow(f"password:{account}", MAX_PER_ACCOUNT, WINDOW)


def allow_login(username: str) -> bool:
    """
    Count an attempt to log in and return whether it may proceed.

    Unknown usernames are counted as well, so that the limit does not tell
    which ones exist.  Call this before making any uncommitted changes (see
    :func:`src.helpers.rate_limit.allow`).

    :param username: The username as entered.  Only a hash of it is stored,
        since people enter their password there by mistake.
    """
    digest = hashlib.sha256(username.lower().encode()).hexdigest()
    return _allow_attempt(f"login:{digest}")


def allow_password_prompt(user_id: int) -> bool:
    """
    Count an attempt to confirm something with the password of a known user.

    Failed logins do not count here, so strangers cannot keep a user who is
    logged in from deleting their account.  The same rules apply as for
    :func:`allow_login`.

    :param user_id: The user whose password is asked for.
    """
    return _allow_attempt(f"prompt:{user_id}")
