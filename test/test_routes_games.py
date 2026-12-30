"""Tests for the security-relevant behaviour of :mod:`src.routes.games`."""

from __future__ import annotations

import re
from typing import Callable, Iterator
from unittest.mock import MagicMock, patch

import pytest
import requests
from flask.testing import FlaskClient
from http_fakes import make_response

from src.models.achievement import Achievement
from src.models.guide import Guide
from src.models.title import Title
from src.models.user import User
from src.models.user_achievement import UserAchievement
from src.models.user_title import UserTitle
from src.routes.games import (
    find_other_platform_achievement_entries,
    find_other_platform_titles,
)

GUIDE_PATHS = [
    "/games/anyone/steam/440/guides",
    "/games/anyone/steam/440/achievement/1/guides",
]


@pytest.mark.parametrize("path", GUIDE_PATHS)
class TestGuideSubmission:
    """Tests for submitting a guide URL."""

    @pytest.fixture(autouse=True)
    def _existing_achievement(
        self, db_session, make_title, make_achievement
    ) -> None:
        """Create the game and achievement that the paths refer to."""
        title = make_title(platform=2, platform_title_id="440")
        make_achievement(title=title, achievement_id="1")
        db_session.commit()

    @pytest.mark.parametrize(
        "url",
        ["", "example.com", "javascript:alert(1)", "data:text/html,x"]
        + ["ftp://example.com/", "https://", "http://["],
    )
    @patch("src.helpers.guide_metadata.fetch_public_text")
    def test_only_web_links_are_accepted(
        self,
        mock_fetch: MagicMock,
        auth_client: FlaskClient,
        path: str,
        url: str,
    ) -> None:
        """Regression test: ``javascript:`` links could be submitted."""
        response = auth_client.post(path, data={"url": url})

        assert "Please provide a" in response.text
        mock_fetch.assert_not_called()
        assert Guide.query.count() == 0

    @patch("src.helpers.guide_metadata.fetch_public_text")
    def test_anonymous_submission_fetches_nothing(
        self, mock_fetch: MagicMock, client: FlaskClient, path: str
    ) -> None:
        """Without a login the URL must not be fetched or stored."""
        response = client.post(path, data={"url": "http://example.com/"})

        assert response.status_code == 302
        assert "/login" in response.headers["Location"]
        mock_fetch.assert_not_called()
        assert Guide.query.count() == 0

    @patch("src.helpers.guide_metadata.fetch_public_text")
    def test_logged_in_submission_stores_metadata(
        self, mock_fetch: MagicMock, auth_client: FlaskClient, path: str
    ) -> None:
        """A logged-in user can still submit a guide."""
        mock_fetch.return_value = "<title>My guide</title>"

        response = auth_client.post(path, data={"url": "http://example.com/"})

        assert response.status_code == 302
        mock_fetch.assert_called_once_with("http://example.com/")
        assert Guide.query.one().title == "My guide"

    def test_internal_page_is_not_disclosed(
        self, auth_client: FlaskClient, path: str
    ) -> None:
        """An internal URL is never contacted, so it yields no metadata."""
        with patch("socket.create_connection") as connect:
            auth_client.post(path, data={"url": "http://127.0.0.1/admin"})

        connect.assert_not_called()
        assert Guide.query.one().title is None


class TestUnknownGames:
    """Guides belong to games and achievements that really exist."""

    @pytest.mark.parametrize("path", GUIDE_PATHS)
    @pytest.mark.parametrize("game_exists", [False, True])
    @patch("src.helpers.guide_metadata.fetch_public_text", return_value="")
    def test_nothing_can_be_made_up(
        self,
        mock_fetch: MagicMock,
        auth_client: FlaskClient,
        db_session,
        make_title,
        game_exists: bool,
        path: str,
    ) -> None:
        """Regression test: this put any text on the public list of games."""
        if game_exists:
            make_title(platform=2, platform_title_id="440")
            db_session.commit()
        query = {"game_name": "BUY PILLS", "achievement_name": "BUY PILLS"}

        auth_client.post(
            path, query_string=query, data={"url": "https://example.com/"}
        )
        page = auth_client.get(path, query_string=query, follow_redirects=True)

        assert "BUY PILLS" not in page.text
        assert Title.query.count() == game_exists
        assert Achievement.query.count() == 0

    def test_names_are_not_patterns(
        self, db_session, make_title, make_achievement
    ) -> None:
        """Regression test: a game named "%" matched every other game."""
        make_title(platform=2, name="Portal")
        halo = make_title(platform=2, name="HALO")
        achievement = make_achievement(title=halo, achievement_name="First")

        assert find_other_platform_titles("%", 1) == []
        assert find_other_platform_achievement_entries("%", "%", 1) == []
        entries = find_other_platform_achievement_entries("Halo", "FIRST", 1)
        assert [entry["achievement"] for entry in entries] == [achievement]


class TestLibraryPage:
    """Tests for the list of a player's games."""

    def test_query_count(
        self,
        client: FlaskClient,
        db_session,
        auth_user,
        make_title,
        record_queries: Callable,
    ) -> None:
        """Regression test: one query was sent for every game."""
        for _ in range(20):
            title = make_title()
            db_session.add(UserTitle(user_id=auth_user.id, title_id=title.id))
        db_session.commit()

        with record_queries() as queries:
            assert client.get("/games/testuser").status_code == 200

        assert len(queries) <= 10


class TestEmptyLibrary:
    """Tests for what the games page says if there are no games."""

    @pytest.fixture(autouse=True)
    def mock_sync(self) -> Iterator[MagicMock]:
        """Keep the page from contacting the platforms."""
        with patch("src.routes.games.sync_user_games", return_value=[]) as mock:
            yield mock

    def _message(self, client: FlaskClient) -> str:
        """Return the message on the page of ``testuser``."""
        page = client.get("/games/testuser").text
        [message] = re.findall(r'<p class="no-results">(.*?)</p>', page, re.S)
        return " ".join(message.split())

    def test_owner_without_linked_account(
        self, auth_client: FlaskClient
    ) -> None:
        """Only the owner can do something about it."""
        message = self._message(auth_client)

        assert "Link an account in" in message
        assert 'href="/settings"' in message

    @pytest.mark.parametrize("column", ["xuid", "steam_id", "psn_id"])
    def test_owner_with_linked_account(
        self, auth_client: FlaskClient, db_session, column: str
    ) -> None:
        """Private profiles look like empty ones."""
        setattr(auth_client._user, column, "1")
        db_session.commit()

        message = self._message(auth_client)

        assert "Your linked accounts returned no games" in message
        assert "privacy settings" in message

    @pytest.mark.parametrize("logged_in", [True, False])
    @pytest.mark.parametrize("steam_id", ["1", None])
    def test_others(
        self,
        client: FlaskClient,
        auth_user: User,
        make_user,
        switch_user: Callable[[FlaskClient, User], None],
        logged_in: bool,
        steam_id: str | None,
    ) -> None:
        """Regression test: everyone was told to link an account.

        The message does not tell whether the player has linked one.
        """
        auth_user.steam_id = steam_id
        if logged_in:
            switch_user(client, make_user())

        message = self._message(client)

        assert message.startswith("testuser has no games to show.")
        assert "/settings" not in message

    def test_failed_sync(
        self, auth_client: FlaskClient, mock_sync: MagicMock
    ) -> None:
        """An outage has nothing to do with the settings of the account."""
        mock_sync.return_value = ["Steam: Failed to reach Steam API."]

        assert "could not be loaded" in self._message(auth_client)

    def test_only_games_without_achievements(
        self, auth_client: FlaskClient, make_title, make_user_title
    ) -> None:
        """Regression test: such games are not listed, so the page was empty."""
        auth_client._user.steam_id = "1"
        make_user_title(
            user=auth_client._user,
            title=make_title(platform=2, total_achievements=0),
        )

        assert "no games with achievements" in self._message(auth_client)


class TestMediaTypeIsNotTakenFromTheUrl:
    """Regression test: a link could remove a player's achievements."""

    def test_unlocked_achievements_are_kept(
        self,
        client: FlaskClient,
        db_session,
        make_user,
        make_title,
        mock_openxbl_api_key: None,
    ) -> None:
        """The wrong format would make unlocked achievements look locked."""
        user = make_user(username="gamer", email="g@example.com", xuid="1")
        title = make_title(platform=1, platform_title_id="5", media_type="Game")
        db_session.add(UserTitle(user_id=user.id, title_id=title.id))
        db_session.commit()

        def fake_request(
            _method: str, url: str, **_kwargs
        ) -> requests.Response:
            achievements = [
                {"id": "1", "name": "A", "progressState": "Achieved"}
            ]
            if "/x360/" in url:
                achievements = []
            return make_response(
                200, {"content": {"achievements": achievements}}
            )

        with patch("requests.request", side_effect=fake_request):
            for query in ("", "?media_type=Xbox360Game"):
                response = client.get(f"/games/gamer/xbox/5{query}")
                assert response.status_code == 200
                assert UserAchievement.query.count() == 1


class TestApiKeyIsNotDisclosed:
    """Failures of the platform APIs must not reveal the API keys."""

    def test_games_page_when_steam_is_unreachable(
        self,
        client: FlaskClient,
        make_user,
        db_session,
        mock_steam_api_key: None,
    ) -> None:
        """The error shown to visitors must not contain the Steam key."""
        make_user(username="gamer", email="gamer@example.com", steam_id="7")
        db_session.commit()
        error = requests.ConnectionError(
            "Max retries exceeded with url: /x?key=fake-steam-key&steamid=7"
        )

        with patch("requests.request", side_effect=error):
            response = client.get("/games/gamer")

        assert response.status_code == 200
        assert "Failed to reach Steam API." in response.text
        assert "fake-steam-key" not in response.text


class TestLibrarySortNames:
    """Tests for the names the player's games list is sorted by."""

    def test_surrounding_whitespace_is_ignored(
        self, client: FlaskClient, make_user, make_title, make_user_title
    ) -> None:
        """A leading space must not put a game at the top of the list."""
        user = make_user(username="ben")
        title = make_title(name=" Medal of Honor: Airborne ")
        make_user_title(user=user, title=title)

        response = client.get("/games/ben")

        assert b'data-name="medal of honor: airborne"' in response.data
