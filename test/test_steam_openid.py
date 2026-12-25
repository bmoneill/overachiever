"""Tests for :mod:`src.api.steam_openid`."""

from __future__ import annotations

from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit

import pytest
import requests

from src.api.steam_openid import (
    STEAM_OPENID_URL,
    SteamOpenIDError,
    build_login_url,
    verify_login,
)

RETURN_TO = "https://overachiever.io/settings/steam/callback?state=abc"
STEAM_ID = "76561198000000001"


def _answer(**overrides: str) -> dict[str, str]:
    """Return the parameters of a valid answer from Steam."""
    fields = {
        "ns": "http://specs.openid.net/auth/2.0",
        "mode": "id_res",
        "op_endpoint": STEAM_OPENID_URL,
        "claimed_id": f"https://steamcommunity.com/openid/id/{STEAM_ID}",
        "identity": f"https://steamcommunity.com/openid/id/{STEAM_ID}",
        "return_to": RETURN_TO,
        "response_nonce": "2026-01-01T00:00:00Zabc",
        "assoc_handle": "1234567890",
        "signed": "signed,op_endpoint,claimed_id,identity,return_to,"
        "response_nonce,assoc_handle",
        "sig": "c2lnbmF0dXJl",
    }
    return {f"openid.{k}": v for k, v in (fields | overrides).items()}


@pytest.fixture()
def steam():
    """Stand in for Steam, which confirms every signature by default."""
    response = MagicMock(text="ns:http://specs.openid.net/\nis_valid:true\n")
    with patch(
        "src.api.steam_openid.requests.post", return_value=response
    ) as post:
        yield post


def test_login_url_asks_steam_to_return_to_us() -> None:
    """The URL leads to Steam and contains the address to come back to."""
    url = urlsplit(build_login_url(RETURN_TO, "https://overachiever.io/"))
    query = parse_qs(url.query)

    assert f"{url.scheme}://{url.netloc}{url.path}" == STEAM_OPENID_URL
    assert query["openid.return_to"] == [RETURN_TO]
    assert query["openid.realm"] == ["https://overachiever.io/"]


class TestVerifyLogin:
    """Tests for :func:`verify_login`."""

    def test_returns_steam_id(self, steam: MagicMock) -> None:
        """A valid answer is confirmed with Steam and yields the Steam ID."""
        args = {**_answer(), "state": "abc"}

        assert verify_login(args, RETURN_TO) == STEAM_ID

        assert steam.call_args.args == (STEAM_OPENID_URL,)
        sent = steam.call_args.kwargs["data"]
        assert sent == _answer(mode="check_authentication")

    @pytest.mark.parametrize(
        "overrides",
        [
            {"mode": "cancel"},
            {"op_endpoint": "https://evil.example/openid"},
            {"return_to": "https://overachiever.io/settings/steam/callback"},
            {"return_to": "https://evil.example/"},
            {"claimed_id": f"https://evil.example/openid/id/{STEAM_ID}"},
            {"claimed_id": f"https://steamcommunity.com/openid/id/{STEAM_ID}1"},
            {
                "claimed_id": f"https://steamcommunity.com/openid/id/{STEAM_ID}\n"
            },
            {"signed": "op_endpoint,return_to,response_nonce"},
            {"signed": ""},
        ],
    )
    def test_invalid_answers_are_rejected(
        self, steam: MagicMock, overrides: dict[str, str]
    ) -> None:
        """Anything that does not match our request is refused right away."""
        with pytest.raises(SteamOpenIDError):
            verify_login(_answer(**overrides), RETURN_TO)
        steam.assert_not_called()

    def test_missing_parameters_are_rejected(self, steam: MagicMock) -> None:
        """Opening the callback without an answer from Steam fails."""
        with pytest.raises(SteamOpenIDError):
            verify_login({}, RETURN_TO)

    @pytest.mark.parametrize(
        "text", ["is_valid:false\n", "", "x:is_valid:true\n"]
    )
    def test_forged_signature_is_rejected(
        self, steam: MagicMock, text: str
    ) -> None:
        """Steam has the last word on whether the answer is genuine."""
        steam.return_value.text = text
        with pytest.raises(SteamOpenIDError, match="did not confirm"):
            verify_login(_answer(), RETURN_TO)

    def test_unreachable_steam_is_rejected(self, steam: MagicMock) -> None:
        """Without confirmation there is no proof."""
        steam.side_effect = requests.ConnectionError
        with pytest.raises(SteamOpenIDError, match="Failed to reach"):
            verify_login(_answer(), RETURN_TO)
