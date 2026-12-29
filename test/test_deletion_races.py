"""Tests that nothing is saved for an account while it is being deleted.

The user of a request is loaded when it starts.  Another request can delete the
account before the first one saves its changes.
"""

from __future__ import annotations

from typing import Any, Callable
from unittest.mock import patch

import pytest
from flask.testing import FlaskClient
from werkzeug.exceptions import NotFound

from src.api.achievement_api import AchievementData
from src.api.library import save_library
from src.api.sync import sync_title_achievements
from src.helpers.account_link import claim_account
from src.helpers.platform import PLATFORM_STEAM
from src.helpers.platform_profiles import save_profile
from src.models import db
from src.models.achievement import Achievement
from src.models.email_verification_token import EmailVerificationToken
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

    with patch(
        "src.helpers.guide_submission.fetch_url_metadata", side_effect=fetch
    ):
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


def test_verification_token_is_not_saved(
    client: FlaskClient, db_session, make_user
) -> None:
    """The account can be verified and deleted in another browser."""
    user_id = make_user().id
    db_session.commit()
    with client.session_transaction() as session:
        session["pending_verification_user_id"] = user_id

    def reserve(_email: str) -> bool:
        """Allow the email after the user was deleted."""
        _delete_in_database(user_id)
        return True

    with patch(
        "src.routes.verify_email.reserve_verification_email",
        side_effect=reserve,
    ):
        response = client.post("/resend-verification")

    assert response.status_code == 404
    assert EmailVerificationToken.query.count() == 0


class TestBetweenCommits:
    """After a commit, the user is loaded again as soon as it is needed."""

    @pytest.fixture()
    def player(
        self, db_session, make_user, make_title, make_user_title
    ) -> User:
        """A player who has a game with two entries on Steam."""
        player = make_user(username="player", steam_id="1")
        title = make_title(platform=PLATFORM_STEAM, platform_title_id="1")
        other = make_title(
            platform=PLATFORM_STEAM,
            platform_title_id="2",
            combined_into_id=title.id,
        )
        make_user_title(user=player, title=title)
        make_user_title(user=player, title=other)
        db_session.commit()
        return player

    @staticmethod
    def _then_delete(function: Callable, user_id: int) -> Callable:
        """Return a function that deletes the user after the original."""

        def replacement(*args: Any) -> Any:
            """Call the original, then delete the user."""
            result = function(*args)
            _delete_in_database(user_id)
            return result

        return replacement

    def test_syncs_of_two_titles(
        self, client: FlaskClient, player: User
    ) -> None:
        """Every entry of a game is synced on its own."""
        achievement = AchievementData(
            achievement_id="A", achievement_name="First", unlocked=True
        )
        sync = self._then_delete(sync_title_achievements, player.id)

        with (
            patch(
                "src.api.sync.SteamAchievementAPI"
                ".get_user_achievements_for_title",
                return_value=[achievement],
            ),
            patch("src.routes.games.sync_title_achievements", side_effect=sync),
        ):
            response = client.get("/games/player/steam/1")

        assert response.status_code == 404

    def test_library_and_count(self, client: FlaskClient, player: User) -> None:
        """The number of achievements is saved after the library."""
        save = self._then_delete(save_library, player.id)

        with (
            patch(
                "src.api.sync.steam_get",
                return_value={"games": [{"appid": 3, "name": "G3"}]},
            ),
            patch("src.api.sync.save_library", side_effect=save),
        ):
            response = client.get("/games/player")

        assert response.status_code == 404

    def test_link_and_profile(
        self, auth_client: FlaskClient, auth_user: User
    ) -> None:
        """The profile is fetched once the account is linked."""
        with auth_client.session_transaction() as session:
            session["steam_link"] = {"user_id": auth_user.id, "return_to": "/"}
        claim = self._then_delete(claim_account, auth_user.id)

        with (
            patch("src.routes.link_steam.verify_login", return_value="1"),
            patch("src.routes.link_steam.claim_account", side_effect=claim),
        ):
            response = auth_client.get("/settings/steam/callback")

        assert response.status_code == 404
        assert PlatformProfile.query.count() == 0


def test_profile_is_not_updated(
    auth_client: FlaskClient,
    auth_user: User,
    run_before_query: Callable[[str, str], list[str]],
) -> None:
    """Changing a user who is already gone is no server error."""
    done = run_before_query(
        "UPDATE users", f"DELETE FROM users WHERE id = {auth_user.id}"
    )

    response = auth_client.post("/profile/testuser/edit", data={"bio": "Hi"})

    assert done
    assert response.status_code == 404
