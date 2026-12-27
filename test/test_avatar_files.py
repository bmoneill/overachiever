"""Tests for re-downloading and deleting cached avatar pictures."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterator
from unittest.mock import MagicMock, patch

import pytest
import requests
from werkzeug.security import generate_password_hash

from src.helpers import image_cache
from src.helpers.account_deletion import delete_account
from src.helpers.avatar_files import remove_unused
from src.helpers.platform import PLATFORM_STEAM
from src.helpers.platform_profiles import delete_profile, save_profile
from src.helpers.profile_fetches import INTERVAL
from src.models import db
from src.models.profile_fetch import ProfileFetch

OLD = "https://images.example.com/old.png"
NEW = "https://images.example.com/new.png"


@pytest.fixture(autouse=True)
def cache(tmp_path: Path) -> Iterator[Path]:
    """Cache images in a temporary directory, without a network."""

    def download(url: str, path: str, timeout: float = 10) -> None:
        Path(path).write_text(url)

    with (
        patch.object(image_cache, "IMAGE_CACHE_DIR", str(tmp_path)),
        patch.object(image_cache, "_download", side_effect=download),
    ):
        yield tmp_path


@pytest.fixture()
def clock() -> Iterator[MagicMock]:
    """Control the time that the daily limit goes by."""
    with patch("src.helpers.profile_fetches.time.time") as mock:
        mock.return_value = 1_000_000
        yield mock


@pytest.fixture()
def steam() -> Iterator[MagicMock]:
    """Replace Steam's profile lookup."""
    with patch(
        "src.api.steam.SteamProfileAPI.fetch_profile",
        return_value=("Ben", OLD),
    ) as mock:
        yield mock


def _cached(cache: Path, url: str) -> bool:
    """Return whether the image of ``url`` is in the cache."""
    return (cache / image_cache.file_name(url)).exists()


def test_replaced_picture_is_deleted(
    make_user, steam, clock, cache: Path
) -> None:
    """Only the current picture is kept."""
    user = make_user(steam_id="1")
    save_profile(user, PLATFORM_STEAM)
    steam.return_value = ("Ben", NEW)
    clock.return_value += INTERVAL

    save_profile(user, PLATFORM_STEAM)

    assert _cached(cache, NEW)
    assert not _cached(cache, OLD)


def test_picture_at_same_url_is_downloaded_again(
    make_user, steam, clock, cache: Path
) -> None:
    """A platform may change a picture without changing its URL."""
    user = make_user(steam_id="1")
    save_profile(user, PLATFORM_STEAM)
    path = cache / image_cache.file_name(OLD)
    path.write_text("outdated")
    clock.return_value += INTERVAL

    save_profile(user, PLATFORM_STEAM)

    assert path.read_text() == OLD


def test_picture_shared_with_another_user_stays(
    make_user, steam, clock, cache: Path
) -> None:
    """Default pictures are used by many."""
    first, second = make_user(steam_id="1"), make_user(steam_id="2")
    save_profile(first, PLATFORM_STEAM)
    save_profile(second, PLATFORM_STEAM)
    steam.return_value = ("Ben", NEW)
    clock.return_value += INTERVAL

    save_profile(first, PLATFORM_STEAM)

    assert _cached(cache, OLD)


@pytest.mark.parametrize("model", ["title", "achievement"])
def test_game_and_achievement_images_stay(
    make_title, make_achievement, db_session, cache: Path, model: str
) -> None:
    """Icons are permanent, even if an avatar had the same URL."""
    (cache / image_cache.file_name(OLD)).write_text("icon")
    stored = f"/static/img/{image_cache.file_name(OLD)}"
    make = make_title if model == "title" else make_achievement
    make(image_url=stored)
    db_session.commit()

    remove_unused([OLD])

    assert _cached(cache, OLD)


def test_unlinked_picture_is_deleted_after_a_day(
    make_user, steam, clock, cache: Path
) -> None:
    """It stays while it may be needed for linking again."""
    user = make_user(steam_id="1")
    save_profile(user, PLATFORM_STEAM)
    url = delete_profile(user, PLATFORM_STEAM)
    user.steam_id = None
    db.session.commit()
    remove_unused([url])
    assert _cached(cache, OLD)

    # Any later query cleans up.
    clock.return_value += INTERVAL
    steam.return_value = ("Ann", NEW)
    save_profile(make_user(steam_id="2"), PLATFORM_STEAM)

    assert not _cached(cache, OLD)
    assert [row.account_id for row in ProfileFetch.query] == ["2"]


def test_deleting_the_account_deletes_the_picture(
    auth_client, auth_user, steam, db_session, cache: Path
) -> None:
    """Nothing of a deleted account is kept."""
    auth_user.steam_id = "1"
    auth_user.password_hash = generate_password_hash("testpass")
    db_session.commit()
    save_profile(auth_user, PLATFORM_STEAM)
    page = auth_client.get("/settings/delete-account").text
    token = page.split('name="csrf_token" value="')[1].split('"')[0]

    auth_client.post(
        "/settings/delete-account",
        data={"password": "testpass", "csrf_token": token},
    )

    assert not _cached(cache, OLD)
    assert ProfileFetch.query.count() == 0


def test_failed_refresh_keeps_the_picture(cache: Path) -> None:
    """An outage does not remove what is cached."""
    path = cache / image_cache.file_name(OLD)
    path.write_text("kept")
    with patch.object(
        image_cache, "_download", side_effect=requests.ConnectionError
    ):
        assert not image_cache.refresh_image(OLD)

    assert path.read_text() == "kept"


def test_path_changes_with_the_picture(cache: Path) -> None:
    """Browsers must not keep showing the old one."""
    assert image_cache.image_version(OLD) is None
    path = cache / image_cache.file_name(OLD)
    path.write_text("image")
    os.utime(path, (100, 100))

    assert image_cache.image_version(OLD) == 100
