"""Tests for the cached Steam icon lookup in :mod:`src.api.sync`."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from src.api.sync import ICON_LOOKUP_EXPIRY, _get_steam_icon_lookup


@patch("src.api.sync.time.monotonic")
@patch("src.api.sync._build_steam_icon_lookup")
def test_lookup_is_reused_until_it_expires(
    mock_build: MagicMock, mock_clock: MagicMock
) -> None:
    """The lookup is built once per expiry time, even when it is empty."""
    mock_build.side_effect = [{}, {"winner": "/static/img/winner.png"}]

    mock_clock.return_value = 0.0
    assert _get_steam_icon_lookup() == {}
    mock_clock.return_value = ICON_LOOKUP_EXPIRY - 1
    assert _get_steam_icon_lookup() == {}
    assert mock_build.call_count == 1

    mock_clock.return_value = ICON_LOOKUP_EXPIRY + 1
    assert "winner" in _get_steam_icon_lookup()
    assert mock_build.call_count == 2
