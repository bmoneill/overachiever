"""Tests for how OpenXBL's rate-limit notice is handled.

The notice arrives with status 200, so it has to be recognised by its body.
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest
import requests

from src.api.achievement_api import AchievementAPIError
from src.api.api_request import ERROR_CACHE_EXPIRY
from src.api.openxbl_limit import is_rate_limit_notice
from src.api.profile import ProfileAPIError
from src.api.xbox import XboxProfileAPI, xbl_get


def _notice(current: int = 64, maximum: int = 60, period: int = 300) -> dict:
    """Build the body that OpenXBL sends when a limit is reached."""
    return {
        "version": 1,
        "currentRequests": current,
        "maxRequests": maximum,
        "periodInSeconds": period,
        "limitType": "Rate",
    }


def _response(body: object) -> requests.Response:
    """Build a real response with status 200 and the given JSON body."""
    response = requests.Response()
    response.status_code = 200
    response._content = json.dumps(body).encode()
    return response


class TestIsRateLimitNotice:
    """Tests for :func:`is_rate_limit_notice`."""

    @pytest.mark.parametrize(
        "body", [_notice(), _notice(current=21, maximum=20, period=15)]
    )
    def test_recognises_notices(self, body: dict) -> None:
        """Both limits that have been seen are recognised."""
        assert is_rate_limit_notice(_response(body))

    @pytest.mark.parametrize(
        "body",
        [
            {"content": {"titles": []}, "code": 200},
            {"titles": []},
            {"limitType": "Rate"},
            [1, 2, 3],
            None,
        ],
    )
    def test_accepts_data(self, body: object) -> None:
        """Anything else counts as data."""
        assert not is_rate_limit_notice(_response(body))

    def test_body_that_is_not_json(self) -> None:
        """A body that cannot be parsed is not a notice."""
        response = requests.Response()
        response._content = b"<html></html>"
        assert not is_rate_limit_notice(response)


@pytest.mark.usefixtures("db_session", "mock_openxbl_api_key")
@patch("src.api.api_request.requests.request")
class TestRateLimitedRequests:
    """A notice is a failure, and is cached only as long as other errors."""

    def test_raises(self, mock_request: MagicMock) -> None:
        """The notice is never returned as if it were data."""
        mock_request.return_value = _response(_notice())
        with pytest.raises(AchievementAPIError, match="rate limit"):
            xbl_get("/v2/titles/1")

    @patch("src.api.response_cache.time.time")
    def test_cached_briefly(
        self, mock_time: MagicMock, mock_request: MagicMock
    ) -> None:
        """The request is repeated once the error cache entry has expired."""
        mock_request.side_effect = [
            _response(_notice()),
            _response({"content": {"titles": []}}),
        ]

        mock_time.return_value = 1000.0
        for _ in range(3):
            with pytest.raises(AchievementAPIError, match="rate limit"):
                xbl_get("/v2/titles/1")
        assert mock_request.call_count == 1

        mock_time.return_value += ERROR_CACHE_EXPIRY + 1
        assert xbl_get("/v2/titles/1") == {"titles": []}
        assert mock_request.call_count == 2

    def test_profile_reports_an_error(self, mock_request: MagicMock) -> None:
        """Profile lookups turn the notice into their own error."""
        mock_request.return_value = _response(_notice())
        with pytest.raises(ProfileAPIError, match="rate limit"):
            XboxProfileAPI().get_user_profile("1")
