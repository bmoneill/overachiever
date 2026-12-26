"""Tests for Xbox 360 icons from Xbox's image server."""

import threading
import time
from pathlib import Path
from unittest.mock import patch

import pytest
import requests

from src.api.xbox import XboxAchievementAPI
from src.helpers import image_cache, x360_icons
from src.helpers.x360_icons import fill_x360_icons, x360_icon_url

URL = "https://image-ssl.xboxlive.com/global/t.4156081c/ach/0/1f"


def _wait_for_downloads() -> None:
    """Wait until no download is pending."""
    deadline = time.monotonic() + 5
    while x360_icons._pending and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not x360_icons._pending


def test_url_uses_hexadecimal_ids():
    """Both IDs are written in hexadecimal."""
    assert x360_icon_url(1096157212, 31) == URL


@patch("src.helpers.x360_icons.fetch_image", return_value=True)
def test_fills_missing_address(mock_fetch):
    """An achievement with only an image ID gets an address."""
    achievement = {"imageId": 31}
    fill_x360_icons("1096157212", [achievement])
    assert achievement["imageResolved"] == URL


@patch("src.helpers.x360_icons.fetch_image", return_value=False)
def test_missing_image_is_left_alone(mock_fetch):
    """No address is set if the server has no image."""
    achievement = {"imageId": 31}
    fill_x360_icons("1096157212", [achievement])
    assert "imageResolved" not in achievement


@pytest.mark.parametrize(
    "title_id, achievement",
    [
        ("1", {"imageId": 1, "imageResolved": "https://example.com/a.png"}),
        ("1", {}),
        ("1", {"imageId": "1"}),
        ("1", {"imageId": -1}),
        ("abc", {"imageId": 1}),
    ],
)
@patch("src.helpers.x360_icons.fetch_image")
def test_nothing_to_download(mock_fetch, title_id, achievement):
    """Nothing is downloaded for known or unusable data."""
    fill_x360_icons(title_id, [dict(achievement)])
    mock_fetch.assert_not_called()


def test_slow_downloads_do_not_hold_up_the_page():
    """Images that are not done in time are left for a later sync."""
    release = threading.Event()
    achievement = {"imageId": 1}
    with (
        patch.object(x360_icons, "TIME_LIMIT", 0.01),
        patch.object(
            x360_icons, "fetch_image", side_effect=lambda _: release.wait(5)
        ),
    ):
        fill_x360_icons("1", [achievement])
        release.set()
        _wait_for_downloads()
    assert "imageResolved" not in achievement


@patch("src.helpers.x360_icons.fetch_image", return_value=True)
def test_repeated_achievement_is_downloaded_once(mock_fetch):
    """Both copies of an achievement get the address from one download."""
    achievements = [{"imageId": 31}, {"imageId": 31}]
    fill_x360_icons("1096157212", achievements)
    mock_fetch.assert_called_once_with(URL)
    assert [a["imageResolved"] for a in achievements] == [URL, URL]


def test_concurrent_syncs_share_downloads():
    """A sync does not download what another one is already downloading."""
    release = threading.Event()
    with (
        patch.object(x360_icons, "TIME_LIMIT", 0.01),
        patch.object(
            x360_icons, "fetch_image", side_effect=lambda _: release.wait(5)
        ) as fetch,
    ):
        fill_x360_icons("1", [{"imageId": 2}])
        fill_x360_icons("1", [{"imageId": 2}])
        release.set()
        _wait_for_downloads()
    fetch.assert_called_once()


def test_downloads_are_limited_across_syncs():
    """All syncs together use a limited number of threads."""
    release = threading.Event()
    with (
        patch.object(x360_icons, "TIME_LIMIT", 0.01),
        patch.object(
            x360_icons, "fetch_image", side_effect=lambda _: release.wait(5)
        ) as fetch,
    ):
        for title_id in ("2", "3"):
            fill_x360_icons(
                title_id,
                [{"imageId": i} for i in range(x360_icons.DOWNLOAD_THREADS)],
            )
        assert fetch.call_count == x360_icons.DOWNLOAD_THREADS
        release.set()
        _wait_for_downloads()


def test_cached_icons_do_not_wait_for_other_games() -> None:
    """A cached game gets its icons while another one fills all threads."""
    release = threading.Event()
    cached = [{"imageId": i} for i in range(20)]
    with (
        patch.object(x360_icons, "TIME_LIMIT", 0.01),
        patch.object(
            x360_icons, "fetch_image", side_effect=lambda _: release.wait(5)
        ),
    ):
        fill_x360_icons(
            "4", [{"imageId": i} for i in range(x360_icons.DOWNLOAD_THREADS)]
        )
        with (
            patch.object(x360_icons, "check_image", return_value=True),
            patch.object(x360_icons, "_download") as download,
        ):
            fill_x360_icons("5", cached)
        release.set()
        _wait_for_downloads()
    download.assert_not_called()
    assert all("imageResolved" in a for a in cached)


def test_known_missing_icon_is_not_queued() -> None:
    """An icon that failed recently neither waits nor gets an address."""
    achievement = {"imageId": 1}
    with (
        patch.object(x360_icons, "check_image", return_value=False),
        patch.object(x360_icons, "_download") as download,
    ):
        fill_x360_icons("6", [achievement])
    download.assert_not_called()
    assert "imageResolved" not in achievement


def test_queued_downloads_stop_when_the_server_is_down(tmp_path: Path) -> None:
    """Only the downloads already running have to time out in an outage."""
    threads = x360_icons.DOWNLOAD_THREADS
    all_running = threading.Barrier(threads, timeout=5)

    def time_out(*_args: object) -> None:
        """Fail once every thread is waiting for the server."""
        all_running.wait()
        raise requests.ConnectTimeout

    achievements = [{"imageId": i} for i in range(threads * 5)]
    with (
        patch.dict(image_cache._failed, clear=True),
        patch.dict(image_cache._unreachable, clear=True),
        patch.object(image_cache, "IMAGE_CACHE_DIR", str(tmp_path)),
        patch.object(image_cache, "_download", side_effect=time_out) as get,
        patch.object(x360_icons, "check_image", image_cache.check_image),
        patch.object(x360_icons, "fetch_image", image_cache.fetch_image),
    ):
        fill_x360_icons("7", achievements)
        _wait_for_downloads()
        assert get.call_count == threads

        # Another game does not try, and therefore does not wait, either.
        fill_x360_icons("8", [{"imageId": 1}])
        assert get.call_count == threads
    assert not any("imageResolved" in a for a in achievements)


@patch("src.helpers.x360_icons.fetch_image", return_value=True)
@patch("src.api.xbox.xbl_get")
def test_sync_of_360_game_has_icons(mock_get, mock_fetch, db_session, app):
    """Locked and unlocked achievements both get icons."""
    mock_get.side_effect = [
        {"achievements": [{"id": 1, "imageId": 31, "unlocked": True}]},
        {"achievements": [{"id": 2, "imageId": 32}]},
    ]
    api = XboxAchievementAPI(xuid="1", media_type="Xbox360Game")

    with app.test_request_context():
        result = api.get_user_achievements_for_title("1", "1096157212")

    assert len(result) == 2
    assert all(a.image_url.startswith("/static/img/") for a in result)


@patch.dict(image_cache._failed, clear=True)
def test_fetch_image_caches_and_remembers_failures(tmp_path):
    """Cached images are not downloaded, and failures are not repeated."""
    with patch.object(image_cache, "IMAGE_CACHE_DIR", str(tmp_path)):
        with patch.object(
            image_cache, "_download", side_effect=requests.HTTPError
        ) as download:
            assert image_cache.fetch_image(URL) is False
            assert image_cache.fetch_image(URL) is False
            download.assert_called_once()

        image_cache._failed.clear()
        with patch.object(image_cache, "_download") as download:
            assert image_cache.fetch_image(URL) is True
            download.assert_called_once()
