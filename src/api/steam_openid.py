"""
Sign in through Steam, which proves who owns a Steam account.

Steam implements OpenID 2.0.  The user is sent to Steam and comes back with a
signed statement containing their Steam ID, which Steam is then asked to
confirm.  No API key is involved.
"""

from __future__ import annotations

import re
from typing import Mapping
from urllib.parse import urlencode

import requests

STEAM_OPENID_URL = "https://steamcommunity.com/openid/login"
TIMEOUT = 10

_NAMESPACE = "http://specs.openid.net/auth/2.0"
_IDENTIFIER_SELECT = f"{_NAMESPACE}/identifier_select"
_CLAIMED_ID = re.compile(r"https://steamcommunity\.com/openid/id/([0-9]{17})")
# Fields we rely on.  Anything not covered by the signature could have been
# altered by the user.
_SIGNED_FIELDS = {"op_endpoint", "claimed_id", "return_to", "response_nonce"}


class SteamOpenIDError(Exception):
    """Raised when a Steam sign-in could not be verified."""


def build_login_url(return_to: str, realm: str) -> str:
    """
    Return the Steam page on which the user signs in.

    :param return_to: The absolute URL Steam sends the user back to.
    :param realm: The site shown to the user, which must contain ``return_to``.
    """
    return f"{STEAM_OPENID_URL}?" + urlencode(
        {
            "openid.ns": _NAMESPACE,
            "openid.mode": "checkid_setup",
            "openid.return_to": return_to,
            "openid.realm": realm,
            "openid.identity": _IDENTIFIER_SELECT,
            "openid.claimed_id": _IDENTIFIER_SELECT,
        }
    )


def verify_login(args: Mapping[str, str], return_to: str) -> str:
    """
    Verify the parameters Steam sent the user back with.

    :param args: The query parameters of the request.
    :param return_to: The value passed to :func:`build_login_url`.
    :return: The user's 64-bit Steam ID.
    :raises SteamOpenIDError: If the sign-in is not valid.
    """
    fields = {k: v for k, v in args.items() if k.startswith("openid.")}
    if fields.get("openid.mode") != "id_res":
        raise SteamOpenIDError("The Steam sign-in was cancelled.")

    signed = set(fields.get("openid.signed", "").split(","))
    claimed_id = _CLAIMED_ID.fullmatch(fields.get("openid.claimed_id", ""))
    if (
        not _SIGNED_FIELDS <= signed
        or fields.get("openid.op_endpoint") != STEAM_OPENID_URL
        or fields.get("openid.return_to") != return_to
        or claimed_id is None
    ):
        raise SteamOpenIDError("The Steam sign-in was not valid.")

    if not _is_confirmed_by_steam(fields):
        raise SteamOpenIDError("Steam did not confirm the sign-in.")
    return claimed_id.group(1)


def _is_confirmed_by_steam(fields: dict[str, str]) -> bool:
    """Ask Steam whether it signed ``fields``.  It confirms this only once."""
    try:
        response = requests.post(
            STEAM_OPENID_URL,
            data={**fields, "openid.mode": "check_authentication"},
            timeout=TIMEOUT,
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise SteamOpenIDError("Failed to reach Steam.") from exc
    return "is_valid:true" in response.text.splitlines()
