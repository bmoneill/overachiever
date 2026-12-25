"""Tests for :mod:`src.api.psn` and the PSN parts of :mod:`src.api.sync`."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import patch

import pytest
import requests
from psn_fakes import ACCOUNT_ID, TITLE_ID, FakePSN, connected_psn

from src.api import psn, psn_client
from src.api.achievement_api import AchievementAPIError
from src.api.profile import ProfileAPIError
from src.api.psn import PSNAchievementAPI, PSNProfileAPI
from src.api.sync import (
    load_title_achievements,
    sync_title_achievements,
    sync_user_games,
)
from src.helpers.platform import PLATFORM_PSN
from src.models import db
from src.models.title import Title
from src.models.user_title import UserTitle


DEFINITIONS = [
    {
        "trophyId": 0,
        "trophyHidden": False,
        "trophyType": "platinum",
        "trophyName": "All Done",
        "trophyDetail": "Earn every trophy.",
        "trophyIconUrl": "https://example.test/0.png",
    },
    {
        "trophyId": 1,
        "trophyHidden": True,
        "trophyType": "bronze",
        "trophyName": "Secret Locked",
        "trophyDetail": "Spoiler.",
    },
    {
        "trophyId": 2,
        "trophyHidden": True,
        "trophyType": "gold",
        "trophyName": "Secret Earned",
        "trophyDetail": "Revealed.",
    },
]
PROGRESS = [
    {"trophyId": 0, "earned": False, "trophyEarnedRate": "0.5"},
    {"trophyId": 1, "earned": False, "trophyEarnedRate": "8.0"},
    {
        "trophyId": 2,
        "earned": True,
        "earnedDateTime": "2024-05-06T07:08:09Z",
        "trophyEarnedRate": "12.8",
    },
]


def _title(title_id: str, name: str, service: str) -> dict[str, Any]:
    """Build one entry of a trophy title list."""
    return {
        "npServiceName": service,
        "npCommunicationId": title_id,
        "trophyTitleName": name,
        "trophyTitleIconUrl": "https://example.test/icon.png",
        "trophyTitlePlatform": "PS5,PSPC" if service == "trophy2" else "PS4",
        "definedTrophies": {"bronze": 1, "silver": 0, "gold": 1, "platinum": 1},
        "earnedTrophies": {"bronze": 0, "silver": 0, "gold": 1, "platinum": 0},
        "progress": 40,
        "lastUpdatedDateTime": "2024-05-06T07:08:09Z",
    }


TITLES = [
    _title(TITLE_ID, "Old Game", "trophy"),
    _title("NPWR20188_00", "New Game", "trophy2"),
]


def _handler(path: str, query: dict[str, list[str]]) -> tuple[int, Any]:
    """Answer like PSN, splitting the title list over two pages."""
    if path.endswith("/trophyTitles"):
        offset = int(query["offset"][0])
        body: dict[str, Any] = {
            "trophyTitles": TITLES[offset : offset + 1],
            "totalItemCount": 2,
        }
        if offset == 0:
            body["nextOffset"] = 1
        return 200, body
    if path.endswith("/trophies"):
        trophies = PROGRESS if "/users/" in path else DEFINITIONS
        return 200, {"trophies": trophies, "totalItemCount": 3}
    if path.endswith("/profile2"):
        if "/missing/" in path:
            return 404, {}
        return 200, {"profile": {"accountId": ACCOUNT_ID, "onlineId": "Ben"}}
    if path.endswith("/profiles"):
        return 200, {
            "onlineId": "Ben",
            "avatars": [
                {"size": "s", "url": "https://example.test/s.png"},
                {"size": "l", "url": "https://example.test/l.png"},
            ],
        }
    return 404, {}


@pytest.fixture(autouse=True)
def server(db_session) -> Generator[FakePSN]:
    """Run each test with a new client connected to a fake PSN."""
    fake = FakePSN(_handler)
    with connected_psn(fake):
        yield fake


class TestPSNAchievementAPI:
    """Tests for :class:`PSNAchievementAPI`."""

    def test_user_trophies(self) -> None:
        """Definitions and progress should be merged and converted."""
        platinum, locked, earned = PSNAchievementAPI(
            "trophy"
        ).get_user_achievements_for_title(ACCOUNT_ID, TITLE_ID)

        assert platinum.platform_id == PLATFORM_PSN
        assert platinum.achievement_id == "0"
        assert platinum.description == "Earn every trophy."
        assert platinum.rarity == 0.5
        assert platinum.image_url
        assert not platinum.unlocked
        assert platinum.time_unlocked is None

        assert locked.description == ""
        assert locked.locked_description == "Hidden trophy."
        assert locked.image_url is None

        assert earned.unlocked
        assert earned.description == "Revealed."
        assert earned.time_unlocked == "2024-05-06T07:08:09+00:00"

    @pytest.mark.parametrize("service", ["trophy", "trophy2"])
    def test_requests_right_service_and_all_groups(
        self, server: FakePSN, service: str
    ) -> None:
        """The saved service should be used, and expansions included."""
        PSNAchievementAPI(service).get_user_achievements_for_title(
            ACCOUNT_ID, TITLE_ID
        )
        assert len(server.calls) == 2
        for path, query in server.calls:
            assert query["npServiceName"] == [service]
            assert "/trophyGroups/all/" in path

    def test_title_trophies_need_no_user(self, server: FakePSN) -> None:
        """Definitions should be fetched alone and returned locked."""
        trophies = PSNAchievementAPI("trophy").get_title_achievements(TITLE_ID)
        assert len(trophies) == 3
        assert not any(t.unlocked for t in trophies)
        assert len(server.calls) == 1

    def test_all_user_trophies(self) -> None:
        """Trophies should be collected across every title."""
        trophies = PSNAchievementAPI().get_user_achievements(ACCOUNT_ID)
        assert len(trophies) == 6

    @pytest.mark.parametrize(
        ("service", "account", "title"),
        [
            ("other", ACCOUNT_ID, TITLE_ID),
            ("trophy", ACCOUNT_ID, "../../me"),
            ("trophy", "me/../x", TITLE_ID),
        ],
    )
    def test_invalid_input_sends_nothing(
        self, server: FakePSN, service: str, account: str, title: str
    ) -> None:
        """Values that would end up in a URL should be checked first."""
        with pytest.raises(AchievementAPIError):
            PSNAchievementAPI(service).get_user_achievements_for_title(
                account, title
            )
        assert server.calls == []


class TestPSNProfileAPI:
    """Tests for :class:`PSNProfileAPI`."""

    def test_resolve_online_id(self) -> None:
        """An online ID should resolve to its account ID."""
        assert PSNProfileAPI().resolve_online_id("Ben") == ACCOUNT_ID

    def test_unknown_online_id(self) -> None:
        """An unknown online ID should raise."""
        with pytest.raises(ProfileAPIError, match="Not found"):
            PSNProfileAPI().resolve_online_id("missing")

    @pytest.mark.parametrize("online_id", ["", "ab", "a/../b", "x" * 17])
    def test_invalid_online_id(self, server: FakePSN, online_id: str) -> None:
        """A malformed online ID should be rejected without a request."""
        with pytest.raises(ProfileAPIError, match="not a valid"):
            PSNProfileAPI().resolve_online_id(online_id)
        assert server.calls == []

    def test_profile(self) -> None:
        """The profile should include the name and large avatar."""
        with patch.object(psn, "try_get_image_path", side_effect=lambda u: u):
            profile = PSNProfileAPI().get_user_profile(ACCOUNT_ID)
        assert profile.name == "Ben"
        assert profile.image_url == "https://example.test/l.png"

    def test_profile_failure(self, server: FakePSN) -> None:
        """A failed request should raise :class:`ProfileAPIError`."""
        server.handler = lambda path, query: (500, {})
        with pytest.raises(ProfileAPIError):
            PSNProfileAPI().get_user_profile(ACCOUNT_ID)

    def test_about_me_is_not_cached(self, server: FakePSN) -> None:
        """A change must be found although the profile is cached."""
        text = "old"
        server.handler = lambda path, query: (200, {"aboutMe": text})
        api = PSNProfileAPI()

        api.get_user_profile(ACCOUNT_ID)
        text = "new"

        assert api.get_about_me(ACCOUNT_ID) == "new"

    def test_refusal_is_a_profile_error(self, server: FakePSN) -> None:
        """Pages only expect this type, and would fail with any other."""
        with (
            patch.object(psn_client, "MAX_VISITOR_REQUESTS_PER_WINDOW", 0),
            pytest.raises(ProfileAPIError, match="Too many requests"),
        ):
            PSNProfileAPI().get_user_profile(ACCOUNT_ID)
        assert server.calls == []


class TestPSNSync:
    """Tests for syncing PSN data to the database."""

    def test_sync_games(self, make_user) -> None:
        """Every page of titles should be saved with its progress."""
        user = make_user(psn_id=ACCOUNT_ID)

        assert sync_user_games(user) == []

        old, new = Title.query.order_by(Title.id).all()
        assert (old.name, old.media_type) == ("Old Game", "trophy")
        assert (new.name, new.media_type) == ("New Game", "trophy2")
        assert old.platform == PLATFORM_PSN
        assert old.total_achievements == 3
        progress = UserTitle.query.filter_by(title_id=old.id).one()
        assert progress.current_achievements == 1
        assert progress.progress_percentage == 40
        assert progress.last_played == "2024-05-06T07:08:09+00:00"
        assert user.achievement_count == 2

    def test_sync_games_refreshes_existing_title(self, make_user) -> None:
        """Stale totals and missing details should be corrected."""
        db.session.add(
            Title(
                name="From A Guide",
                platform=PLATFORM_PSN,
                platform_title_id=TITLE_ID,
                total_achievements=1,
            )
        )
        user = make_user(psn_id=ACCOUNT_ID)

        assert sync_user_games(user) == []

        title = Title.find_by_platform(PLATFORM_PSN, TITLE_ID)
        assert title.total_achievements == 3
        assert title.media_type == "trophy"
        assert title.image_url

    def test_image_failures_do_not_stop_sync(self, make_user) -> None:
        """Games, trophies and profiles should load without their images."""
        user = make_user(psn_id=ACCOUNT_ID)
        with patch(
            "src.helpers.image_cache.get_image_path",
            side_effect=requests.exceptions.ConnectTimeout,
        ):
            assert sync_user_games(user) == []
            sync_title_achievements(user, PLATFORM_PSN, TITLE_ID)
            assert PSNProfileAPI().get_user_profile(ACCOUNT_ID).image_url == ""

        title = Title.find_by_platform(PLATFORM_PSN, TITLE_ID)
        assert title.image_url is None
        assert title.achievements.count() == 3

        sync_user_games(user)
        assert title.image_url is not None

    def test_sync_query_count(self, make_user, record_queries, server) -> None:
        """Large libraries should not need a query for every game."""
        user = make_user(psn_id=ACCOUNT_ID)
        db.session.commit()
        titles = [
            _title(f"NPWR{i:05}_00", f"Game {i}", "trophy") for i in range(50)
        ]

        server.handler = lambda path, query: (
            200,
            {"trophyTitles": titles, "totalItemCount": 50},
        )

        assert sync_user_games(user) == []
        with record_queries() as queries:
            assert sync_user_games(user) == []

        assert UserTitle.query.count() == 50
        assert len(queries) <= 8

    def test_sync_games_reports_errors(self, make_user, server) -> None:
        """A PSN failure should be returned with its platform name."""
        server.handler = lambda path, query: (403, {})
        errors = sync_user_games(make_user(psn_id=ACCOUNT_ID))
        assert len(errors) == 1
        assert errors[0].startswith("PSN: ")

    def test_unlinked_user_sends_nothing(self, make_user, server) -> None:
        """Users without a PSN account should not cause requests."""
        assert sync_user_games(make_user()) == []
        assert server.calls == []

    def test_sync_title(self, make_user, server) -> None:
        """Trophies should be saved, trusting the stored service name."""
        user = make_user(psn_id=ACCOUNT_ID)
        sync_user_games(user)
        server.calls.clear()

        sync_title_achievements(user, PLATFORM_PSN, TITLE_ID)

        assert server.calls[0][1]["npServiceName"] == ["trophy"]
        unlocked, locked = load_title_achievements(
            user.id, PLATFORM_PSN, TITLE_ID
        )
        assert [a.name for a in unlocked] == ["Secret Earned"]
        assert len(locked) == 2
        title = Title.find_by_platform(PLATFORM_PSN, TITLE_ID)
        assert title.name == "Old Game"

    def test_secret_trophy_stays_hidden_from_others(
        self, auth_client, auth_user, make_user, server
    ) -> None:
        """One user earning a secret trophy must not reveal it to others."""
        earner = make_user(psn_id="1")
        sync_user_games(earner)
        sync_title_achievements(earner, PLATFORM_PSN, TITLE_ID)
        auth_user.psn_id = ACCOUNT_ID
        db.session.commit()
        sync_user_games(auth_user)

        def nothing_earned(path: str, query: dict) -> tuple[int, Any]:
            """Answer as PSN does for a user with no trophies."""
            if path.endswith("/trophies") and "/users/" in path:
                return 200, {
                    "trophies": [{"trophyId": i} for i in range(3)],
                }
            return _handler(path, query)

        page = f"/games/{{}}/psn/{TITLE_ID}"
        shown = auth_client.get(page.format(earner.username)).text
        assert "Revealed." in shown

        server.handler = nothing_earned
        hidden = auth_client.get(page.format(auth_user.username)).text
        assert "Secret Earned" in hidden
        assert "revealed." not in hidden.lower()
        assert "Hidden trophy." in hidden
        assert "Earn every trophy." in hidden

    def test_sync_title_not_linked(self, make_user) -> None:
        """A user without a PSN account should get a clear error."""
        with pytest.raises(AchievementAPIError, match="no linked PSN"):
            sync_title_achievements(make_user(), PLATFORM_PSN, TITLE_ID)

    def test_sync_unknown_title(self, make_user, server) -> None:
        """An unsynced title should be refused without a request."""
        user = make_user(psn_id=ACCOUNT_ID)
        with pytest.raises(AchievementAPIError, match="not been synced"):
            sync_title_achievements(user, PLATFORM_PSN, TITLE_ID)
        assert server.calls == []

    def test_load_unknown_title(self, db_session) -> None:
        """Loading an unknown title should return empty lists."""
        assert load_title_achievements(1, PLATFORM_PSN, TITLE_ID) == ([], [])
