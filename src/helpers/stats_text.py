"""
How a player's stats are put into words, for posts and link previews.

If some of the player's unlocks are not known, the numbers are only lower
limits.  They are then called that, and left out if they are 0.
"""

from __future__ import annotations

from .stats import PeriodStats


def _amount(count: int, noun: str, is_partial: bool) -> str:
    """Return a phrase such as ``"3 games"`` or ``"at least 3 games"``."""
    plural = "" if count == 1 else "s"
    return f"{'at least ' if is_partial else ''}{count:,} {noun}{plural}"


def stats_post_text(
    period: PeriodStats,
    achievement_count: int,
    game_count: int,
    is_partial: bool = False,
) -> str:
    """
    Return the text of a post about a player's own stats.

    :param period: The period that the post is about.
    :param achievement_count: Number of achievements unlocked within it.
    :param game_count: Number of games completed within it.
    :param is_partial: Whether there may be more of both.
    """
    when = (
        f"In {period.key}"
        if period.is_year
        else f"In the {period.label.lower()}"
    )
    text = (
        f"{when} I unlocked "
        f"{_amount(achievement_count, 'achievement', is_partial)}"
    )
    if game_count or not is_partial:
        text += f" and 100% completed {_amount(game_count, 'game', is_partial)}"
    return text + "."


def stats_summary(
    period: PeriodStats,
    achievement_count: int,
    game_count: int,
    is_partial: bool = False,
) -> str:
    """
    Return the description of a stats page in link previews.

    The parameters are those of :func:`stats_post_text`.
    """
    if is_partial and not achievement_count:
        return "Achievements unlocked and games 100% completed."
    text = (
        f"{period.label}: "
        f"{_amount(achievement_count, 'achievement', is_partial)} unlocked"
    )
    if game_count or not is_partial:
        text += f", {_amount(game_count, 'game', is_partial)} 100% completed"
    return text + "."
