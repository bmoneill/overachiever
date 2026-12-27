"""The order in which pinned games and achievements are shown."""

from __future__ import annotations

from typing import Any

from ..models import db
from ..models.pinned_achievement import PinnedAchievement
from ..models.pinned_game import PinnedGame
from .transactions import lock_database

# The showcase lists that can be reordered, by the name the page uses.
PIN_MODELS: dict[str, type] = {
    "games": PinnedGame,
    "achievements": PinnedAchievement,
}


def showcase_order(model: type) -> tuple[Any, Any]:
    """
    Return the ``order_by`` clauses for a showcase list.

    Items without a position were pinned after the last reordering, so they
    come last, in the order they were pinned in.

    :param model: :class:`PinnedGame` or :class:`PinnedAchievement`.
    """
    return model.position.asc().nulls_last(), model.id.asc()


def reorder(model: type, user_id: int, pin_ids: list[int]) -> bool:
    """
    Store a new order for one of a user's showcase lists and commit it.

    :param model: :class:`PinnedGame` or :class:`PinnedAchievement`.
    :param user_id: The owner of the showcase.
    :param pin_ids: The IDs of all of the user's pins, in the new order.
    :return: ``False``, without changing anything, if ``pin_ids`` does not
        list each of the user's pins exactly once.
    """
    # Keeps pins from being added or removed while their order is stored.
    lock_database()
    pins = {
        pin.id: pin
        for pin in model.query.filter_by(user_id=user_id).populate_existing()
    }
    if sorted(pin_ids) != sorted(pins):
        db.session.rollback()
        return False
    for position, pin_id in enumerate(pin_ids):
        pins[pin_id].position = position
    db.session.commit()
    return True
