"""
Steam OpenID 2.0 helpers.

Steam acts as an OpenID 2.0 provider. No registration or API key is needed.
The only identity data returned is the user's SteamID64.
"""

from __future__ import annotations

import re
from urllib.parse import urlencode

import requests

STEAM_OPENID_URL = "https://steamcommunity.com/openid/login"
_CLAIMED_ID_RE = re.compile(r"^https://steamcommunity\.com/openid/id/(\d{17})$")
_OPENID_NS = "http://specs.openid.net/auth/2.0"
_IDENTIFIER_SELECT = "http://specs.openid.net/auth/2.0/identifier_select"


def build_login_url(return_to: str, realm: str) -> str:
    """
    Build the Steam sign-in URL.

    :param return_to: Absolute callback URL (should carry a CSRF state).
    :param realm: The site root; ``return_to`` must fall under it.
    """
    params = {
        "openid.ns": _OPENID_NS,
        "openid.mode": "checkid_setup",
        "openid.return_to": return_to,
        "openid.realm": realm,
        "openid.identity": _IDENTIFIER_SELECT,
        "openid.claimed_id": _IDENTIFIER_SELECT,
    }
    return f"{STEAM_OPENID_URL}?{urlencode(params)}"


def verify_response(
    args: dict[str, str], expected_return_to: str
) -> str | None:
    """
    Verify a Steam OpenID callback and return the SteamID64.

    The assertion is checked locally (mode, return_to, claimed id shape) and
    then confirmed with Steam via ``check_authentication``. Returns ``None``
    for anything that fails.

    :param args: The callback's query parameters.
    :param expected_return_to: The exact ``return_to`` sent in the request.
    """
    if args.get("openid.ns") != _OPENID_NS:
        return None
    if args.get("openid.mode") != "id_res":
        return None
    if args.get("openid.return_to") != expected_return_to:
        return None
    if args.get("openid.op_endpoint") != STEAM_OPENID_URL:
        return None

    claimed = args.get("openid.claimed_id", "")
    match = _CLAIMED_ID_RE.match(claimed)
    if match is None or args.get("openid.identity") != claimed:
        return None

    payload = {k: v for k, v in args.items() if k.startswith("openid.")}
    payload["openid.mode"] = "check_authentication"
    try:
        response = requests.post(STEAM_OPENID_URL, data=payload, timeout=10)
    except requests.RequestException:
        return None
    if response.status_code != 200:
        return None
    lines = response.text.splitlines()
    if "is_valid:true" not in lines:
        return None
    return match.group(1)
