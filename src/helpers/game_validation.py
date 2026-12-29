"""Checking of matched games by comparing their achievements."""

from __future__ import annotations

from collections import defaultdict

from ..models.achievement import Achievement
from ..models.title import Title
from .game_matching import GameMatcher, lock_game
from .names import normalize_name

# The achievement names of each title by its ID.  They are empty if the
# achievements are not known.
AchievementNames = dict[int, set[str]]


def regroup_by_achievements(title: Title) -> bool:
    """Correct which entries named like ``title`` are the same game.

    Different games can have the same name, such as "DOOM" from 1993 and from
    2016.  They are recognized by not having a single achievement name in
    common.  To be called when the achievements of ``title`` become known.

    If the game of ``title`` turns out to consist of different games, it is
    split.  Entries whose achievements are not known can not be assigned to
    any of them, so they are on their own until this is called for them.

    Every part is then combined with the other games of the same name that it
    has an achievement name in common with.  Otherwise, an entry that was
    matched with the wrong game would never find the right one.

    Decisions made by hand are kept: entries that were combined stay together,
    and those that were taken out of a game are not combined again.  The
    caller is responsible for committing the session.

    :return: Whether any entry belongs to a different game than before.
    """
    titles = lock_game(title)
    names = _achievement_names(titles)
    if not names[title.id]:
        return False

    parts, undecided = _split(titles, names)
    games = _games_with_same_name(titles)
    names |= _achievement_names([t for game in games for t in game])
    for part in parts:
        games = _add(part, games, names)

    # All of them have to be updated, so any() must not stop at the first.
    return any([_link(game) for game in games + undecided])


def _achievement_names(titles: list[Title]) -> AchievementNames:
    """Return the normalized achievement names of ``titles``."""
    names: AchievementNames = {title.id: set() for title in titles}
    if names:
        rows = Achievement.query.with_entities(
            Achievement.title_id, Achievement.achievement_name
        ).filter(Achievement.title_id.in_(names))
        for title_id, name in rows:
            names[title_id].add(normalize_name(name))
    return {title_id: found - {""} for title_id, found in names.items()}


def _games_with_same_name(titles: list[Title]) -> list[list[Title]]:
    """Return the titles of all other games named like one of ``titles``."""
    matcher = GameMatcher(titles[0].platform)
    game_ids = set(matcher.games_named(title.name for title in titles))
    game_ids.discard(titles[0].game_id)
    if not game_ids:
        return []

    games: dict[int, list[Title]] = defaultdict(list)
    # They may have been loaded before the database was locked.
    for title in (
        Title.query.filter(Title.game_id.in_(game_ids))  # pylint: disable=no-member
        .order_by(Title.id)
        .populate_existing()
    ):
        games[title.game_id].append(title)
    return [games[game_id] for game_id in sorted(games)]


def _have_common_name(
    first: list[Title], second: list[Title], names: AchievementNames
) -> bool:
    """Return whether any achievement name exists in both games."""
    found = set().union(*(names[title.id] for title in first))
    return any(not found.isdisjoint(names[title.id]) for title in second)


def _split(
    titles: list[Title], names: AchievementNames
) -> tuple[list[list[Title]], list[list[Title]]]:
    """Split the titles of a game into the different games they belong to.

    :return: The games, and separately the entries that could belong to any of
        them.  If there is only one game, it includes these entries.
    """
    by_hand = [title for title in titles if title.matched_manually]
    entries = [[title] for title in titles if not title.matched_manually]
    if by_hand:
        entries.insert(0, by_hand)

    games: list[list[Title]] = []
    undecided: list[list[Title]] = []
    for entry in entries:
        if not any(names[title.id] for title in entry):
            undecided.append(entry)
            continue
        for game in [g for g in games if _have_common_name(entry, g, names)]:
            games.remove(game)
            entry = game + entry
        games.append(entry)

    if len(games) == 1:
        return [titles], []
    return games, undecided


def _add(
    game: list[Title], others: list[list[Title]], names: AchievementNames
) -> list[list[Title]]:
    """Return ``others`` and ``game``, combined with those that are the same."""
    result: list[list[Title]] = []
    for other in others:
        displaced = _find_displaced(game, other, names)
        if displaced is None:
            result.append(other)
            continue
        game = [title for title in game + other if title not in displaced]
        result.extend([title] for title in displaced)
    return [*result, game]


def _find_displaced(
    game: list[Title], other: list[Title], names: AchievementNames
) -> list[Title] | None:
    """Return the titles that must leave for two games to be combined.

    Two entries of one platform are different games or editions.  If one of
    them was matched by its name only, it gives way to the other.

    :return: ``None`` if the games are different or have to stay separate.
    """
    if (
        not _have_common_name(game, other, names)
        or _is_separated(game)
        or _is_separated(other)
        or (_is_by_hand(game) and _is_by_hand(other))
    ):
        return None

    shared = {t.platform for t in game} & {t.platform for t in other}
    displaced = [
        title
        for title in game + other
        if title.platform in shared
        and not title.matched_manually
        and not names[title.id]
    ]
    remaining = [
        {title.platform for title in titles if title not in displaced}
        for titles in (game, other)
    ]
    return displaced if remaining[0].isdisjoint(remaining[1]) else None


def _is_by_hand(game: list[Title]) -> bool:
    """Return whether someone decided about any title of a game."""
    return any(title.matched_manually for title in game)


def _is_separated(game: list[Title]) -> bool:
    """Return whether someone decided that a title is not combined."""
    return len(game) == 1 and _is_by_hand(game)


def _link(game: list[Title]) -> bool:
    """Store that the given titles are one game.

    A main title stays the main title.  If there are several, or none, one
    that was combined by hand is preferred.

    :return: Whether this changed anything.
    """
    main, *others = sorted(
        game,
        key=lambda t: (
            t.combined_into_id is not None,
            not t.matched_manually,
            t.id,
        ),
    )
    targets = {main: None} | {other: main.id for other in others}
    changed = False
    for title, target in targets.items():
        if title.combined_into_id != target:
            title.combined_into_id = target
            changed = True
    return changed
