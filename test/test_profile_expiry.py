"""Tests for deleting retrieved platform profiles after a day."""

from __future__ import annotations

from pathlib import Path
from typing import Iterator
from unittest.mock import MagicMock, patch

import pytest
from flask.testing import FlaskClient
from sqlalchemy.exc import OperationalError

from src import app as src_app
from src.helpers import image_cache, profile_expiry
from src.helpers.account_deletion import delete_account
from src.helpers.avatar_files import remove_unused
from src.helpers.platform import PLATFORM_STEAM
from src.helpers.platform_profiles import delete_profile, save_profile
from src.helpers.profile_fetches import INTERVAL
from src.models import db
from src.models.profile_fetch import ProfileFetch
from src.models.user import User

AVATAR = "https://images.example.com/avatar.png"


@pytest.fixture(autouse=True)
def cache(tmp_path: Path) -> Iterator[Path]:
    """Cache images in a temporary directory, without a network."""

    def download(url: str, path: str, timeout: float = 10) -> None:
        """Write a file in place of the picture."""
        Path(path).write_text(url)

    with (
        patch.object(image_cache, "IMAGE_CACHE_DIR", str(tmp_path)),
        patch.object(image_cache, "_download", side_effect=download),
        patch(
            "src.api.steam.SteamProfileAPI.fetch_profile",
            return_value=("Ben", AVATAR),
        ),
    ):
        yield tmp_path


@pytest.fixture(autouse=True)
def clock() -> Iterator[MagicMock]:
    """Control the time that profiles are kept for."""
    with patch("src.helpers.profile_fetches.time.time") as mock:
        mock.return_value = 1_000_000
        yield mock


@pytest.fixture(autouse=True)
def uptime(monkeypatch: pytest.MonkeyPatch) -> Iterator[MagicMock]:
    """Control the time between checks, none of which has happened yet."""
    monkeypatch.setattr(profile_expiry, "_last_check", None)
    with patch("src.helpers.profile_expiry.time.monotonic") as mock:
        mock.return_value = 50.0
        yield mock


@pytest.fixture()
def unlinked(make_user) -> User:
    """Return a user who has linked an account and unlinked it again."""
    user = make_user(steam_id="1")
    save_profile(user, PLATFORM_STEAM)
    url = delete_profile(user, PLATFORM_STEAM)
    user.steam_id = None
    db.session.commit()
    remove_unused([url])
    return user


def test_any_request_deletes_expired_profiles(
    client: FlaskClient, unlinked: User, clock, uptime, cache: Path
) -> None:
    """Regression test: they stayed until somebody else linked an account."""
    urls = delete_account(unlinked.id)
    db.session.commit()
    remove_unused(urls)

    clock.return_value += INTERVAL - 1
    client.get("/login")
    assert ProfileFetch.query.count() == 1
    assert list(cache.iterdir())

    clock.return_value += 1
    uptime.return_value += profile_expiry.CHECK_INTERVAL
    client.get("/login")
    assert ProfileFetch.query.count() == 0
    assert not list(cache.iterdir())


def test_checks_only_once_in_a_while(client: FlaskClient, uptime) -> None:
    """Not every request has to query the database."""
    with patch.object(
        profile_expiry.profile_fetches, "delete_expired"
    ) as delete:
        client.get("/login")
        uptime.return_value += profile_expiry.CHECK_INTERVAL - 1
        client.get("/login")
        assert delete.call_count == 1

        uptime.return_value += 1
        client.get("/login")
        assert delete.call_count == 2


def test_failure_does_not_break_the_page(client: FlaskClient) -> None:
    """The database may be locked by another request."""
    with patch.object(
        profile_expiry.profile_fetches,
        "delete_expired",
        side_effect=OperationalError("DELETE", {}, Exception("locked")),
    ):
        assert client.get("/login").status_code == 200


def test_application_checks() -> None:
    """The fixtures use an application of their own."""
    hooks = src_app.before_request_funcs[None]

    assert profile_expiry.delete_expired_profiles in hooks
