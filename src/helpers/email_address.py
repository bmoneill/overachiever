"""
Rules for the email addresses of accounts.

New addresses consist of ASCII characters only.  Browsers refuse others in the
name of a mailbox as well, and convert those in its domain.  This also means
that SQLite can ignore case when it compares addresses, which it only does for
ASCII letters.
"""

from __future__ import annotations

import re

MAX_EMAIL_LENGTH: int = 254
EMAIL_RULES: str = "Please enter a valid email address."

_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
# What browsers accept in a field of the type "email", except that the domain
# must contain a dot.
_EMAIL = re.compile(
    rf"[A-Za-z0-9.!#$%&'*+/=?^_`{{|}}~-]+@{_LABEL}(?:\.{_LABEL})+"
)


def normalize_email(address: str) -> str | None:
    """
    Return ``address`` in the form in which it is stored.

    International domain names are converted, e.g. ``"a@bücher.example"`` to
    ``"a@xn--bcher-kva.example"``.  Case is kept.

    :param address: The address as entered by the user.
    :return: The address, or ``None`` if it is not valid.
    """
    mailbox, _, domain = address.strip().rpartition("@")
    try:
        domain = domain.encode("idna").decode("ascii")
    except UnicodeError:
        return None
    normalized = f"{mailbox}@{domain}"
    if len(normalized) > MAX_EMAIL_LENGTH or not _EMAIL.fullmatch(normalized):
        return None
    return normalized
