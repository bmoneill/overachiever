"""Tests that nothing is saved for an account while it is being deleted.

The user of a request is loaded when it starts.  Another request can delete the
account before the first one saves its changes.
"""

from __future__ import annotations

from typing import Callable
from unittest.mock import patch

import pytest
from flask.testing import FlaskClient
from werkzeug.exceptions import NotFound

from src.helpers.account_link import claim_account
from src.helpers.platform import PLATFORM_STEAM
from src.helpers.platform_profiles import save_profile
from src.models import db
from src.models.achievement import Achievement
from src.models.guide import Guide
from src.models.guide_rating import GuideRating
from src.models.login_session import LoginSession
from src.models.pinned_achievement import PinnedAchievement
from src.models.pinned_game import PinnedGame
from src.models.platform_profile import PlatformProfile
from src.models.title import Title
from src.models.user import User
from src.models.user_follow import UserFollow


@pytest.fixture()
def achievement(db_session, make_title, make_achievement) -> Achievement:
    """An achievement of an Xbox game, for which guides can be submitted."""
    achievement = make_achievement(title=make_title(platform=1))
    db_session.commit()
    return achievement


def _delete_in_database(user_id: int) -> None:
    """Delete a user without the session of the request noticing."""
    connection = db.session.connection().connection.driver_connection
    connection.execute(f"DELETE FROM users WHERE id = {user_id}")
    connection.commit()


def test_login_is_not_saved(client: FlaskClient, db_session, make_user) -> None:
    """Checking the password takes a moment as well."""
    user_id = make_user(username="player", email_verified=True).id
    db_session.commit()

    def check(_hash: str, _password: str) -> bool:
        """Accept the password after the user was deleted."""
        _delete_in_database(user_id)
        return True

    with patch("src.routes.login.check_password_hash", side_effect=check):
        response = client.post(
            "/login", data={"username": "player", "password": "testpass"}
        )

    assert response.status_code == 404
    assert LoginSession.query.count() == 0


@pytest.mark.parametrize("for_achievement", [False, True])
def test_guide_is_not_saved(
    auth_client: FlaskClient,
    auth_user: User,
    achievement: Achievement,
    for_achievement: bool,
) -> None:
    """Fetching the title of a guide leaves plenty of time to be deleted."""
    user_id = auth_user.id
    url = f"/games/testuser/xbox/{achievement.title.platform_title_id}"
    if for_achievement:
        url += f"/achievement/{achievement.achievement_id}"

    def fetch(_url: str) -> tuple[str, str]:
        """Return the metadata after the user was deleted."""
        _delete_in_database(user_id)
        return "Title", "Description"

    with patch("src.routes.games.fetch_url_metadata", side_effect=fetch):
        response = auth_client.post(
            f"{url}/guides", data={"url": "https://example.com/guide"}
        )

    assert response.status_code == 404
    assert Guide.query.count() == 0


@pytest.mark.parametrize("deleted", ["follower", "followed"])
def test_follow_is_not_saved(
    auth_client: FlaskClient,
    auth_user: User,
    db_session,
    make_user,
    run_before_query: Callable[[str, str], list[str]],
    deleted: str,
) -> None:
    """Both users have to exist."""
    other = make_user(username="other")
    db_session.commit()
    user_id = auth_user.id if deleted == "follower" else other.id
    done = run_before_query(
        "FROM user_follows", f"DELETE FROM users WHERE id = {user_id}"
    )

    response = auth_client.post("/profile/other/follow")

    assert done
    assert response.status_code == 404
    assert UserFollow.query.count() == 0


@pytest.mark.parametrize(
    ("url", "model"),
    [
        ("/showcase/add-game", PinnedGame),
        ("/showcase/add-achievement", PinnedAchievement),
    ],
)
def test_pin_is_not_saved(
    auth_client: FlaskClient,
    auth_user: User,
    achievement: Achievement,
    run_before_query: Callable[[str, str], list[str]],
    url: str,
    model: type[db.Model],
) -> None:
    """Nothing is added to the showcase of a deleted user."""
    title: Title = achievement.title
    done = run_before_query(
        f"FROM {model.__tablename__}",
        f"DELETE FROM users WHERE id = {auth_user.id}",
    )

    response = auth_client.post(
        url,
        data={
            "platform_id": title.platform,
            "title_id": title.platform_title_id,
            "achievement_id": achievement.achievement_id,
        },
    )

    assert done
    assert response.status_code == 404
    assert model.query.count() == 0


def test_rating_is_not_saved(
    auth_client: FlaskClient,
    auth_user: User,
    db_session,
    make_guide,
    run_before_query: Callable[[str, str], list[str]],
) -> None:
    """A deleted user does not count towards the rating of a guide."""
    guide_id = make_guide().id
    db_session.commit()
    done = run_before_query(
        "FROM guide_rating", f"DELETE FROM users WHERE id = {auth_user.id}"
    )

    response = auth_client.post(
        f"/api/guides/{guide_id}/rate", json={"rating": True}
    )

    assert done
    assert response.status_code == 404
    assert GuideRating.query.count() == 0


def test_profile_of_linked_account_is_not_saved(db_session, make_user) -> None:
    """The platform is asked for the profile after the account is linked."""
    user = make_user(steam_id="1")
    db_session.commit()
    user_id = user.id

    def fetch(_account_id: str, fresh: bool = False) -> tuple[str, str]:
        """Return the profile after the user was deleted."""
        assert fresh
        _delete_in_database(user_id)
        return "Player", ""

    with (
        patch("src.api.steam.SteamProfileAPI.fetch_profile", side_effect=fetch),
        pytest.raises(NotFound),
    ):
        save_profile(user, PLATFORM_STEAM)

    assert PlatformProfile.query.count() == 0


def test_account_is_not_linked(db_session, make_user) -> None:
    """The previous owner only loses the link if somebody else gets it."""
    user, previous = make_user(), make_user(steam_id="1")
    db_session.commit()
    # Loaded before the deletion, as by the request that verifies the account.
    assert user.steam_id is None
    _delete_in_database(user.id)

    with pytest.raises(NotFound):
        claim_account(user, "steam_id", "1")

    assert previous.steam_id == "1"
