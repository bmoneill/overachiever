"""Tests for :mod:`src.helpers.steam_openid`."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from src.helpers.steam_openid import (
    STEAM_OPENID_URL,
    build_login_url,
    verify_response,
)

RETURN_TO = "http://localhost/auth/steam/callback?state=abc"
STEAM_ID = "76561198000000000"


def _args(**overrides: str) -> dict[str, str]:
    """Return a valid callback argument dict with optional overrides."""
    args = {
        "openid.ns": "http://specs.openid.net/auth/2.0",
        "openid.mode": "id_res",
        "openid.op_endpoint": STEAM_OPENID_URL,
        "openid.claimed_id": f"https://steamcommunity.com/openid/id/{STEAM_ID}",
        "openid.identity": f"https://steamcommunity.com/openid/id/{STEAM_ID}",
        "openid.return_to": RETURN_TO,
        "openid.sig": "sig",
    }
    args.update(overrides)
    return args


def _steam_says(text: str, status: int = 200) -> MagicMock:
    """Build a fake ``requests`` response."""
    resp = MagicMock()
    resp.status_code = status
    resp.text = text
    return resp


class TestBuildLoginUrl:
    """Tests for :func:`build_login_url`."""

    def test_contains_required_params(self) -> None:
        """The URL targets Steam and carries return_to and realm."""
        url = build_login_url(RETURN_TO, "http://localhost/")

        assert url.startswith(STEAM_OPENID_URL)
        assert "openid.mode=checkid_setup" in url
        assert "openid.realm=http%3A%2F%2Flocalhost%2F" in url


class TestVerifyResponse:
    """Tests for :func:`verify_response`."""

    def test_valid_assertion_returns_steam_id(self) -> None:
        """A confirmed assertion yields the SteamID64."""
        with patch(
            "src.helpers.steam_openid.requests.post",
            return_value=_steam_says("ns:...\nis_valid:true\n"),
        ) as post:
            assert verify_response(_args(), RETURN_TO) == STEAM_ID
        sent = post.call_args.kwargs["data"]
        assert sent["openid.mode"] == "check_authentication"

    def test_steam_rejects(self) -> None:
        """is_valid:false returns None."""
        with patch(
            "src.helpers.steam_openid.requests.post",
            return_value=_steam_says("is_valid:false\n"),
        ):
            assert verify_response(_args(), RETURN_TO) is None

    def test_wrong_return_to(self) -> None:
        """A mismatched return_to is rejected without calling Steam."""
        with patch("src.helpers.steam_openid.requests.post") as post:
            result = verify_response(
                _args(**{"openid.return_to": "http://evil/"}), RETURN_TO
            )
        assert result is None
        post.assert_not_called()

    def test_bad_claimed_id(self) -> None:
        """A claimed id that is not a Steam profile URL is rejected."""
        bad = "https://evil.example/openid/id/76561198000000000"
        with patch("src.helpers.steam_openid.requests.post") as post:
            result = verify_response(
                _args(**{"openid.claimed_id": bad, "openid.identity": bad}),
                RETURN_TO,
            )
        assert result is None
        post.assert_not_called()

    def test_identity_must_match_claimed_id(self) -> None:
        """identity differing from claimed_id is rejected."""
        other = "https://steamcommunity.com/openid/id/76561198000000001"
        assert (
            verify_response(_args(**{"openid.identity": other}), RETURN_TO)
            is None
        )

    def test_wrong_mode(self) -> None:
        """Only id_res assertions are accepted."""
        assert (
            verify_response(_args(**{"openid.mode": "cancel"}), RETURN_TO)
            is None
        )

    def test_network_error(self) -> None:
        """A network failure returns None."""
        import requests

        with patch(
            "src.helpers.steam_openid.requests.post",
            side_effect=requests.ConnectionError,
        ):
            assert verify_response(_args(), RETURN_TO) is None
