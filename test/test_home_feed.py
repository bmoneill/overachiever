"""Tests for :mod:`src.helpers.home_feed`."""

from __future__ import annotations

from src.helpers import home_feed
from src.helpers.platform import PLATFORM_STEAM


class TestRecentUnlocks:
    """Tests for :func:`home_feed.get_recent_unlocks`."""

    def test_newest_first_and_limited(
        self, make_user, make_user_achievement
    ) -> None:
        """Unlocks from every player are merged, newest first."""
        alice, bob = make_user(username="alice"), make_user(username="bob")
        make_user_achievement(user=alice, time_unlocked="2025-01-01T00:00:00Z")
        make_user_achievement(user=bob, time_unlocked="2025-03-01T00:00:00Z")
        make_user_achievement(user=alice, time_unlocked="2025-02-01T00:00:00Z")

        unlocks = home_feed.get_recent_unlocks(limit=2)

        assert [u.username for u in unlocks] == ["bob", "alice"]
        assert unlocks[1].when == "Feb 1, 2025"

    def test_skips_unknown_unlock_times(self, make_user_achievement) -> None:
        """Missing and placeholder dates never reach the feed."""
        make_user_achievement(time_unlocked=None)
        make_user_achievement(time_unlocked="0001-01-01T00:00:00Z")

        assert home_feed.get_recent_unlocks() == []


    def test_skips_future_unlocks(self, make_user_achievement) -> None:
        """Regression test: they stayed on top of the home page."""
        make_user_achievement(time_unlocked="2999-01-01T00:00:00Z")
        past = make_user_achievement(time_unlocked="2025-01-01T00:00:00Z")

        unlocks = home_feed.get_recent_unlocks()

        assert [u.achievement for u in unlocks] == [past.achievement]


class TestRarestUnlocks:
    """Tests for :func:`home_feed.get_rarest_unlocks`."""

    def test_only_unlocked_with_known_rarity(
        self, make_achievement, make_user_achievement
    ) -> None:
        """Locked achievements and unknown or 0% rarities are excluded."""
        common = make_achievement(rarity=40.0)
        rare = make_achievement(rarity=0.5)
        for achievement in (
            common,
            rare,
            make_achievement(rarity=0.0),
            make_achievement(rarity=None),
        ):
            make_user_achievement(achievement=achievement)
        make_achievement(rarity=0.1)  # nobody has this one

        assert home_feed.get_rarest_unlocks() == [rare, common]

    def test_one_per_game(
        self, make_title, make_achievement, make_user_achievement
    ) -> None:
        """Only the rarest achievement of each game is returned."""
        title = make_title()
        rarest = make_achievement(title=title, rarity=0.5)
        for achievement in (make_achievement(title=title, rarity=2.0), rarest):
            make_user_achievement(achievement=achievement)

        assert home_feed.get_rarest_unlocks() == [rarest]

    def test_shared_achievement_listed_once(
        self, make_achievement, make_user_achievement
    ) -> None:
        """An achievement held by several players appears once."""
        rare = make_achievement(rarity=0.5)
        make_user_achievement(achievement=rare)
        make_user_achievement(achievement=rare)

        assert home_feed.get_rarest_unlocks() == [rare]


class TestPopularGames:
    """Tests for :func:`home_feed.get_popular_games`."""

    def test_ordered_by_player_count(self, make_title, make_user_title) -> None:
        """The game with the most players comes first."""
        niche, hit = make_title(name="A Niche"), make_title(name="Z Hit")
        make_user_title(title=niche)
        make_user_title(title=hit)
        make_user_title(title=hit)

        games = home_feed.get_popular_games()

        assert [(g.title, g.players) for g in games] == [(hit, 2), (niche, 1)]

    def test_skips_steam_games_without_achievements(
        self, make_title, make_user_title
    ) -> None:
        """Steam entries with no achievements are left out."""
        make_user_title(
            title=make_title(platform=PLATFORM_STEAM, total_achievements=0)
        )

        assert home_feed.get_popular_games() == []


class TestCommunityStats:
    """Tests for :func:`home_feed.get_community_stats`."""

    def test_empty_database(self, db_session) -> None:
        """Every total is zero when there is no data."""
        assert home_feed.get_community_stats() == home_feed.CommunityStats(
            players=0, achievements=0, games=0, guides=0
        )

    def test_counts_verified_players_only(self, make_user, make_title) -> None:
        """Accounts that never confirmed their email are not counted."""
        make_user(email_verified=True, achievement_count=7)
        make_user(email_verified=True, achievement_count=5)
        make_user(email_verified=False, achievement_count=100)
        make_title()

        stats = home_feed.get_community_stats()

        assert (stats.players, stats.achievements, stats.games) == (2, 12, 1)


def test_top_achievers_ordered_without_zeroes(make_user) -> None:
    """Players with nothing unlocked are not ranked."""
    second = make_user(achievement_count=3)
    make_user(achievement_count=0)
    first = make_user(achievement_count=9)

    assert home_feed.get_top_achievers() == [first, second]


def test_recent_guides_newest_first(make_guide) -> None:
    """Guides are ordered by submission time."""
    old = make_guide(created_at="2025-01-01 00:00:00")
    new = make_guide(created_at="2025-02-01 00:00:00")

    assert home_feed.get_recent_guides() == [new, old]


def test_recent_guides_name_their_game(
    db_session, make_title, make_guide, record_queries
) -> None:
    """Regression test: guides without an achievement did not.

    The names are part of the query for the guides.
    """
    for i in range(5):
        make_title(name=f"Game {i}", platform=2, platform_title_id=str(i))
        make_guide(platform_id=2, title_id=str(i), achievement_id=None)
    db_session.commit()
    db_session.expire_all()

    with record_queries() as queries:
        names = {guide.game_name for guide in home_feed.get_recent_guides()}

    assert names == {f"Game {i}" for i in range(5)}
    assert len(queries) == 1
