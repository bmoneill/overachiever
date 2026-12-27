"""Tests for re-downloading and deleting cached avatar pictures."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterator
from unittest.mock import MagicMock, patch

import pytest
import requests
from werkzeug.exceptions import NotFound
from werkzeug.security import generate_password_hash

from src.helpers import image_cache
from src.helpers.account_deletion import delete_account
from src.helpers.account_link import claim_account
from src.helpers.avatar_files import remove_unused
from src.helpers.avatars import get_avatar_url, set_avatar
from src.helpers.platform import PLATFORM_STEAM
from src.helpers.platform_profiles import delete_profile, save_profile
from src.helpers.profile_fetches import INTERVAL, claim
from src.models import db
from src.models.platform_profile import PlatformProfile
from src.models.profile_fetch import ProfileFetch
from src.models.user import User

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


class TestFailedDownload:
    """Tests for an image server that fails while the platform answers."""

    @pytest.fixture()
    def user(self, make_user, steam, clock, cache: Path) -> User:
        """Return a user whose picture was retrieved a day ago."""
        user = make_user(steam_id="1")
        assert set_avatar(user, PLATFORM_STEAM)
        clock.return_value += INTERVAL
        return user

    @staticmethod
    def _save_during_outage(user: User) -> None:
        """Save the picture while no image can be downloaded."""
        with patch.object(
            image_cache, "_download", side_effect=requests.ConnectionError
        ):
            assert set_avatar(user, PLATFORM_STEAM)

    def test_working_picture_is_kept(
        self, app, user, steam, cache: Path
    ) -> None:
        """Regression test: it was replaced by one that does not exist."""
        steam.return_value = ("Ben", NEW)
        with app.test_request_context():
            self._save_during_outage(user)

            assert _cached(cache, OLD)
            assert image_cache.file_name(OLD) in get_avatar_url(user)

    @pytest.mark.parametrize("url", [OLD, NEW])
    def test_can_be_repeated_at_once(
        self, app, user, steam, cache: Path, url: str
    ) -> None:
        """Regression test: it used up the retrieval of that day."""
        (cache / image_cache.file_name(OLD)).write_text("outdated")
        steam.return_value = ("Ben", url)
        with app.test_request_context():
            self._save_during_outage(user)

            assert set_avatar(user, PLATFORM_STEAM)
            assert image_cache.file_name(url) in get_avatar_url(user)

        assert (cache / image_cache.file_name(url)).read_text() == url

    def test_first_picture_is_retried_by_pages(
        self, make_user, steam, cache: Path
    ) -> None:
        """Without a picture to keep, the address of the new one is stored."""
        user = make_user(steam_id="1")
        with patch.object(
            image_cache, "_download", side_effect=requests.ConnectionError
        ):
            assert save_profile(user, PLATFORM_STEAM)

        assert PlatformProfile.query.one().avatar_url == OLD

    def test_removed_picture_is_not_kept(self, app, user, steam) -> None:
        """Having no picture anymore is not a failed download."""
        steam.return_value = ("Ben", "")
        with app.test_request_context():
            assert not set_avatar(user, PLATFORM_STEAM)
            assert get_avatar_url(user) is None


@pytest.mark.parametrize("linked_before", [True, False])
def test_account_deleted_during_download_leaves_nothing(
    make_user, steam, clock, cache: Path, linked_before: bool
) -> None:
    """Regression test: the picture was written after the deletion."""
    user = make_user(steam_id="1")
    db.session.commit()
    user_id = user.id
    if linked_before:
        save_profile(user, PLATFORM_STEAM)
        clock.return_value += INTERVAL
        steam.return_value = ("Ben", NEW)

    def deleted_meanwhile(url: str, path: str, timeout: float = 10) -> None:
        """Finish the download after another request deleted the user."""
        urls = delete_account(user_id)
        db.session.commit()
        remove_unused(urls)
        Path(path).write_text(url)

    with (
        patch.object(image_cache, "_download", side_effect=deleted_meanwhile),
        pytest.raises(NotFound),
    ):
        save_profile(user, PLATFORM_STEAM)

    assert not list(cache.iterdir())
    assert ProfileFetch.query.count() == 0


def test_unlinking_during_refresh_leaves_no_old_picture(
    make_user, steam, clock, cache: Path
) -> None:
    """Regression test: nothing referred to the old file anymore."""
    user = make_user(steam_id="1")
    save_profile(user, PLATFORM_STEAM)
    clock.return_value += INTERVAL

    def unlinked_meanwhile(
        _account_id: str, fresh: bool = False
    ) -> tuple[str, str]:
        """Answer after another request unlinked the account."""
        url = delete_profile(user, PLATFORM_STEAM)
        user.steam_id = None
        db.session.commit()
        remove_unused([url])
        return "Ben", NEW

    steam.side_effect = unlinked_meanwhile
    save_profile(user, PLATFORM_STEAM)

    assert not _cached(cache, OLD)
    # The new one is only kept for linking again within a day.
    clock.return_value += INTERVAL
    claim(PLATFORM_STEAM, "2")
    assert not list(cache.iterdir())


def test_late_answer_leaves_no_picture_of_a_newer_one(
    make_user, steam, clock, cache: Path
) -> None:
    """Regression test: it replaced the only reference to that picture."""
    previous, owner = make_user(steam_id="1"), make_user()

    def linked_meanwhile(
        _account_id: str, fresh: bool = False
    ) -> tuple[str, str]:
        """Answer after the owner has linked the account and unlinked it."""
        steam.side_effect = None
        claim_account(owner, "steam_id", "1")
        save_profile(owner, PLATFORM_STEAM)
        url = delete_profile(owner, PLATFORM_STEAM)
        owner.steam_id = None
        db.session.commit()
        remove_unused([url])
        return "Ben", NEW

    steam.side_effect = linked_meanwhile
    save_profile(previous, PLATFORM_STEAM)

    assert ProfileFetch.query.one().avatar_url == OLD
    clock.return_value += INTERVAL
    claim(PLATFORM_STEAM, "2")
    assert not list(cache.iterdir())
