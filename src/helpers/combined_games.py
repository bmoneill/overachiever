"""Queries for games that have entries on several platforms."""

from __future__ import annotations

from collections import defaultdict
from typing import Iterable

from sqlalchemy import and_, or_
from sqlalchemy.sql import ColumnElement

from ..models.guide import Guide
from ..models.title import Title
from .platform import PLATFORM_ID_MAP


def platform_slugs(platform_ids: Iterable[int]) -> list[str]:
    """Return the names of platforms, sorted and without repetitions."""
    return sorted({PLATFORM_ID_MAP.get(p, "unknown") for p in platform_ids})


def platforms_by_game(game_ids: list[int]) -> dict[int, list[str]]:
    """Return the platforms that each of the given games is on."""
    found: dict[int, set[int]] = defaultdict(set)
    rows = Title.query.with_entities(Title.game_id, Title.platform).filter(
        Title.game_id.in_(game_ids)
    )
    for game_id, platform in rows:
        found[game_id].add(platform)
    return {game_id: platform_slugs(ids) for game_id, ids in found.items()}


def guides_of(titles: list[Title]) -> ColumnElement[bool]:
    """Return a filter for the guides that belong to any of ``titles``."""
    return or_(
        *(
            and_(
                Guide.platform_id == title.platform,
                Guide.title_id == title.platform_title_id,
            )
            for title in titles
        )
    )
