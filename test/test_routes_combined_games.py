"""Tests for the pages of games that are on several platforms."""

from __future__ import annotations

import re
from types import SimpleNamespace
from typing import Callable, Iterator
from unittest.mock import MagicMock, patch
from urllib.parse import unquote

import pytest
from flask.testing import FlaskClient

from src.api.achievement_api import AchievementAPIError
from src.helpers import home_feed
from src.helpers.platform import PLATFORM_STEAM, PLATFORM_XBOX
from src.helpers.share import DEFAULT_PUBLIC_BASE_URL
from src.models.guide import Guide


@pytest.fixture()
def game(db_session, make_title, make_achievement) -> SimpleNamespace:
    """A game with one shared achievement, and one more on each platform."""
    xbox = make_title(
        name="Skyrim", platform=PLATFORM_XBOX, platform_title_id="7"
    )
    steam = make_title(
        name="SKYRIM",
        platform=PLATFORM_STEAM,
        platform_title_id="8",
        combined_into_id=xbox.id,
    )
    result = SimpleNamespace(
        xbox=xbox,
        steam=steam,
        shared_xbox=make_achievement(xbox, achievement_name="Dragon Soul"),
        shared_steam=make_achievement(steam, achievement_name="DRAGON SOUL!"),
        only_xbox=make_achievement(xbox, achievement_name="Only Xbox"),
        only_steam=make_achievement(steam, achievement_name="Only Steam"),
    )
    db_session.commit()
    return result


@pytest.fixture(autouse=True)
def mock_sync() -> Iterator[MagicMock]:
    """Keep the pages from contacting the platforms."""
    with patch("src.routes.games.sync_title_achievements") as mock:
        yield mock


def _icons(html: str) -> list[str]:
    """Return the names of the platform icons in ``html``, in order."""
    return re.findall(r'class="platform-icon[^>]*?alt="([^"]*)"', html, re.S)


def _part(page: str, name: str, tag: str = "article") -> str:
    """Return the only element of a type that contains ``name``."""
    parts = re.findall(rf"<{tag}\b.*?</{tag}>", page, re.S)
    [part] = [part for part in parts if name in part]
    return part


class TestDirectory:
    """Tests for the list of all games, and pages like it."""

    def test_listed_once(
        self, client: FlaskClient, db_session, game, make_guide, make_title
    ) -> None:
        """The card covers both platforms, and counts nothing twice."""
        make_guide(
            achievement=game.only_steam,
            platform_id=PLATFORM_STEAM,
            title_id="8",
        )
        make_title(name="Halo")
        db_session.commit()

        card = _part(client.get("/games").text, "Skyrim", tag="a")

        assert "SKYRIM" not in card
        assert _icons(card) == ["Steam", "Xbox"]
        assert 'data-platform="steam xbox"' in card
        assert f"/games/title/{game.xbox.id}" in card
        assert "3 achievements" in card
        assert "1 guide<" in card

    def test_guides_index(
        self, client: FlaskClient, db_session, game, make_guide
    ) -> None:
        """Guides of both platforms are counted together."""
        for platform_id, title_id in ((1, "7"), (2, "8")):
            make_guide(platform_id=platform_id, title_id=title_id)
        db_session.commit()

        card = _part(client.get("/guides").text, "Skyrim", tag="a")

        assert _icons(card) == ["Steam", "Xbox"]
        assert "2 guides" in card

    def test_home_page(
        self, client, game, make_user, make_user_title, make_user_achievement
    ) -> None:
        """A player with both versions is one player of one game."""
        user = make_user()
        make_user_title(user, game.xbox)
        make_user_title(user, game.steam)
        game.only_xbox.rarity, game.only_steam.rarity = 2.0, 1.0
        make_user_achievement(user, game.only_xbox)
        make_user_achievement(user, game.only_steam)

        [popular] = home_feed.get_popular_games()

        assert popular.title is game.xbox
        assert popular.players == 1
        assert popular.platforms == ["steam", "xbox"]
        assert home_feed.get_community_stats().games == 1
        assert home_feed.get_rarest_unlocks() == [game.only_steam]
        assert client.get("/").status_code == 200


class TestPublicGamePage:
    """Tests for ``GET /games/title/<int:title_id>``."""

    @pytest.mark.parametrize("entry", ["xbox", "steam"])
    def test_achievements(self, client: FlaskClient, game, entry: str) -> None:
        """Each achievement is shown once, with its platforms."""
        page = client.get(f"/games/title/{getattr(game, entry).id}").text

        assert "<h1>Skyrim</h1>" in page
        assert "3 achievements" in page
        assert _icons(_part(page, "Dragon Soul")) == ["Steam", "Xbox"]
        assert _icons(_part(page, "Only Xbox")) == ["Xbox"]
        assert _icons(_part(page, "Only Steam")) == ["Steam"]

    def test_rarity_names_the_platform(
        self, client: FlaskClient, db_session, game
    ) -> None:
        """Platforms have different players, and so different rarities."""
        game.shared_xbox.rarity, game.shared_steam.rarity = 30.0, 5.0
        game.only_xbox.rarity = 9.0
        db_session.commit()
        page = client.get(f"/games/title/{game.xbox.id}").text

        assert "30.0% of players have this on Xbox" in page
        assert "5.0% of players have this on Steam" in page
        assert "9.0% of players have this<" in page


class TestPlayerPages:
    """Tests for the library and achievements of a player."""

    @pytest.fixture()
    def owner(
        self,
        db_session,
        game,
        auth_user,
        make_user_title,
        make_user_achievement,
    ):
        """A player who has the game on both platforms."""
        make_user_title(auth_user, game.xbox, current_achievements=1)
        make_user_title(auth_user, game.steam, current_achievements=2)
        make_user_achievement(auth_user, game.shared_steam)
        make_user_achievement(auth_user, game.only_steam)
        make_user_achievement(auth_user, game.only_xbox)
        db_session.commit()
        return auth_user

    def test_library(self, client: FlaskClient, owner) -> None:
        """One card shows the progress on each platform."""
        card = _part(client.get("/games/testuser").text, "Skyrim", tag="a")

        assert sorted(_icons(card)) == ["Steam", "Xbox"]
        assert "1 of 10 achievements" in card
        assert "2 of 10 achievements" in card

    @pytest.mark.parametrize("path", ["xbox/7", "steam/8"])
    def test_achievements(
        self, client: FlaskClient, owner, mock_sync: MagicMock, path: str
    ) -> None:
        """Both platforms are synced and shown, whichever was opened."""
        page = client.get(f"/games/testuser/{path}").text

        assert [call.args[1:] for call in mock_sync.call_args_list] == [
            (PLATFORM_XBOX, "7"),
            (PLATFORM_STEAM, "8"),
        ]
        assert "3 of 3 unlocked" in page
        assert _icons(_part(page, "Dragon Soul")) == ["Steam", "Xbox (locked)"]
        assert _icons(_part(page, "Only Xbox")) == ["Xbox"]

    def test_separated_by_the_sync(
        self, client: FlaskClient, owner, game, mock_sync: MagicMock
    ) -> None:
        """Achievements of a game that turns out to be different are gone."""

        def separate(*_args) -> None:
            game.steam.combined_into_id = None

        mock_sync.side_effect = separate
        page = client.get("/games/testuser/xbox/7").text

        assert "Only Xbox" in page
        assert "Only Steam" not in page

    def test_one_platform_fails(
        self, client: FlaskClient, owner, mock_sync: MagicMock
    ) -> None:
        """The other platform is still synced."""
        mock_sync.side_effect = [AchievementAPIError("down"), None]
        page = client.get("/games/testuser/xbox/7").text

        assert mock_sync.call_count == 2
        assert "API unavailable (down)" in page
        assert "Only Steam" in page

    def test_game_owned_on_one_platform(
        self, client, db_session, game, auth_user, make_user_title, mock_sync
    ) -> None:
        """Platforms the player does not use are left out."""
        make_user_title(auth_user, game.steam)
        db_session.commit()
        page = client.get("/games/testuser/steam/8").text

        assert mock_sync.call_count == 1
        assert "Only Steam" in page
        assert "Only Xbox" not in page
        assert client.get("/games/testuser/xbox/7").status_code == 302

    def test_repeated_names_are_paired_as_elsewhere(
        self,
        client,
        db_session,
        game,
        owner,
        make_achievement,
        make_user_achievement,
    ) -> None:
        """Regression test: the pairs depended on what was unlocked."""
        first, second = (
            make_achievement(game.xbox, achievement_name="Twin", description=d)
            for d in ("First twin", "Second twin")
        )
        make_achievement(game.steam, achievement_name="Twin")
        make_user_achievement(owner, second)
        db_session.commit()

        for path in ("testuser/xbox/7", f"title/{game.xbox.id}"):
            page = client.get(f"/games/{path}").text
            assert _icons(_part(page, first.description)) == ["Steam", "Xbox"]
            assert _icons(_part(page, second.description)) == ["Xbox"]

    def test_showcase(
        self, auth_client: FlaskClient, game, owner, db_session
    ) -> None:
        """The version that was unlocked is the one that gets pinned."""
        path = "/games/testuser/xbox/7"
        row = _part(auth_client.get(path).text, "Dragon Soul")
        form = dict(re.findall(r'name="(\w+)"\s+value="([^"]*)"', row))
        assert form["platform_id"] == str(PLATFORM_STEAM)

        auth_client.post("/showcase/add-achievement", data=form)
        page = auth_client.get(path).text

        assert "In showcase" in _part(page, "Dragon Soul")
        assert "In showcase" not in _part(page, "Only Xbox")


    def test_sharing(self, auth_client: FlaskClient, game, owner) -> None:
        """Links lead to platforms where there is something to share."""
        page = auth_client.get("/games/testuser/xbox/7").text
        links = {
            unquote(url).removeprefix(DEFAULT_PUBLIC_BASE_URL)
            for url in re.findall(r"sharer\.php\?u=([^\"]+)", page)
        }
        steam, xbox = "/share/testuser/steam/8", "/share/testuser/xbox/7"

        assert links == {
            # Two were unlocked on Steam, but only one on Xbox.
            steam,
            f"{steam}/achievement/{game.shared_steam.achievement_id}",
            f"{steam}/achievement/{game.only_steam.achievement_id}",
            f"{xbox}/achievement/{game.only_xbox.achievement_id}",
        }
        assert "completed 20% of SKYRIM (2/10 achievements) on Steam" in page
        for link in links:
            assert auth_client.get(link).status_code == 200


class TestGuides:
    """Guides are shared by all platforms of a game."""

    @pytest.fixture(autouse=True)
    def _guides(self, db_session, game, make_guide) -> None:
        """Add a guide for the game and one for an achievement, on Steam."""
        steam = {"platform_id": PLATFORM_STEAM, "title_id": "8"}
        make_guide(achievement=game.shared_steam, title="Souls", **steam)
        make_guide(achievement_id=None, title="Basics", **steam)
        db_session.commit()

    def test_public_page(self, client: FlaskClient) -> None:
        """All guides are found through either platform."""
        page = client.get("/guides/xbox/7").text

        assert "Souls" in page
        assert "Basics" in page
        assert _icons(_part(page, "Dragon Soul", tag="h3")) == ["Steam", "Xbox"]

    def test_player_pages(self, auth_client: FlaskClient, game) -> None:
        """There is no need to submit a guide for each platform."""
        path = "/games/testuser/xbox/7"
        game_page = auth_client.get(f"{path}/guides").text
        page = auth_client.get(
            f"{path}/achievement/{game.shared_xbox.achievement_id}/guides"
        ).text

        assert "Basics" in game_page
        assert "Souls" in page
        assert "Also on other platforms" not in game_page + page

    @patch("src.routes.games.fetch_public_text", return_value="")
    def test_duplicates(
        self, _fetch: MagicMock, auth_client: FlaskClient, game
    ) -> None:
        """A guide can not be added again on the other platform."""
        existing = Guide.query.filter_by(title="Souls").one()
        auth_client.post(
            "/games/testuser/xbox/7/achievement/"
            f"{game.shared_xbox.achievement_id}/guides",
            data={"url": existing.url},
        )

        assert Guide.query.count() == 2


class TestChangesMeanwhile:
    """Another request can change a game while a page is being built."""

    SEPARATE = "UPDATE titles SET combined_into_id = NULL"
    # The part of a query which looks up the titles of a game.
    GAME_TITLES = "OR titles.combined_into_id ="

    @pytest.fixture(autouse=True)
    def _owner(self, db_session, game, auth_user, make_user_title) -> None:
        """Add the Steam version to the library of the player."""
        make_user_title(auth_user, game.steam)
        db_session.commit()

    def test_separated_while_sync_fails(
        self, client: FlaskClient, db_session, mock_sync: MagicMock
    ) -> None:
        """Regression test: the page showed the other game's achievements."""

        def separate(*_args) -> None:
            raw = db_session.connection().connection.driver_connection
            raw.execute(self.SEPARATE)
            raw.commit()
            raise AchievementAPIError("private")

        mock_sync.side_effect = separate
        page = client.get("/games/testuser/steam/8").text

        assert "Only Steam" in page
        assert "Only Xbox" not in page

    def test_game_page(self, client: FlaskClient, run_before_query) -> None:
        """Regression test: the game was not found in the library."""
        interfered = run_before_query(self.GAME_TITLES, self.SEPARATE)
        response = client.get("/games/testuser/steam/8")

        assert interfered
        assert response.status_code == 200
        assert "Only Steam" in response.text

    def test_achievement_guides(
        self, client: FlaskClient, game, run_before_query
    ) -> None:
        """Regression test: the page raised StopIteration."""
        path = f"achievement/{game.only_steam.achievement_id}/guides"
        interfered = run_before_query(self.GAME_TITLES, self.SEPARATE)
        response = client.get(f"/games/testuser/steam/8/{path}")

        assert interfered
        assert response.status_code == 200

    @pytest.mark.parametrize("path", ["/", "/guides"])
    def test_combined_between_queries(
        self,
        client: FlaskClient,
        db_session,
        auth_user,
        make_title,
        make_user_title,
        make_guide,
        run_before_query,
        path: str,
    ) -> None:
        """Regression test: the platforms of the game were missing."""
        psn = make_title(name="Unknown Title", platform=0)
        make_user_title(auth_user, psn)
        make_guide(platform_id=0, title_id=psn.platform_title_id)
        db_session.commit()
        interfered = run_before_query(
            "coalesce(titles.combined_into_id, titles.id) IN",
            f"UPDATE titles SET combined_into_id = 1 WHERE id = {psn.id}",
        )
        response = client.get(path)

        assert interfered
        assert response.status_code == 200
        assert _icons(_part(response.text, "Unknown Title", tag="a")) == [
            "PlayStation"
        ]


def test_directory_query_count(
    client, db_session, make_title, make_achievement, record_queries: Callable
) -> None:
    """The number of queries does not depend on the number of games."""
    for _ in range(20):
        xbox = make_title()
        make_achievement(xbox)
        make_achievement(make_title(platform=2, combined_into_id=xbox.id))
    db_session.commit()

    with record_queries() as queries:
        assert client.get("/games").status_code == 200

    assert len(queries) <= 6
