"""Tests for reordering the items of a profile showcase."""

from __future__ import annotations

from typing import Callable

import pytest
from flask.testing import FlaskClient
from sqlalchemy import create_engine, inspect

from src.db import _NEW_PIN_COLUMNS, _add_columns
from src.helpers.showcase_order import showcase_order
from src.models.pinned_achievement import PinnedAchievement
from src.models.pinned_game import PinnedGame
from src.models.user import User

KINDS = [("games", PinnedGame), ("achievements", PinnedAchievement)]


@pytest.fixture()
def pin(make_pinned_game, make_pinned_achievement) -> Callable:
    """Return a function that pins new items of a kind for a user."""
    factories = {
        PinnedGame: make_pinned_game,
        PinnedAchievement: make_pinned_achievement,
    }

    def _pin(model: type, user: User, count: int = 3) -> list[int]:
        return [factories[model](user=user).id for _ in range(count)]

    return _pin


def stored_order(model: type, user: User) -> list[int]:
    """Return the IDs of a user's pins in the order they are shown in."""
    query = model.query.filter_by(user_id=user.id)
    return [row.id for row in query.order_by(*showcase_order(model))]


def post(client: FlaskClient, kind: str, order: list) -> int:
    """Send a new order and return the status code."""
    data = {"kind": kind, "order": [str(value) for value in order]}
    return client.post("/showcase/reorder", data=data).status_code


@pytest.mark.parametrize(("kind", "model"), KINDS)
class TestReorder:
    """Tests for ``POST /showcase/reorder``."""

    def test_stores_order(
        self, kind: str, model: type, auth_client, auth_user, pin, db_session
    ) -> None:
        """The pins are shown in the order that was sent."""
        first, second, third = pin(model, auth_user)
        db_session.commit()

        assert post(auth_client, kind, [third, first, second]) == 204
        assert stored_order(model, auth_user) == [third, first, second]

    def test_new_pin_comes_last(
        self, kind: str, model: type, auth_client, auth_user, pin, db_session
    ) -> None:
        """Pinning after a reordering appends to the list."""
        first, second = pin(model, auth_user, 2)
        db_session.commit()
        post(auth_client, kind, [second, first])

        (third,) = pin(model, auth_user, 1)

        assert stored_order(model, auth_user) == [second, first, third]

    @pytest.mark.parametrize(
        "change",
        [
            lambda own, other: own[:-1],
            lambda own, other: own + own[:1],
            lambda own, other: own[:-1] + other,
            lambda own, other: own + other,
            lambda own, other: [],
        ],
        ids=["missing", "repeated", "foreign", "extra", "empty"],
    )
    def test_rejects_other_sets_of_pins(
        self,
        kind: str,
        model: type,
        change: Callable,
        auth_client,
        auth_user,
        make_user,
        pin,
        db_session,
    ) -> None:
        """Only each of the user's own pins, exactly once, is accepted."""
        own = pin(model, auth_user)
        stranger = make_user()
        other = pin(model, stranger, 1)
        db_session.commit()

        assert post(auth_client, kind, change(own[::-1], other)) == 409
        rows = model.query.all()
        assert all(row.position is None for row in rows)


@pytest.mark.parametrize(
    ("kind", "order"), [("guides", ["1"]), ("", []), ("games", ["a"])]
)
def test_rejects_malformed_requests(
    kind: str, order: list[str], auth_client
) -> None:
    """Unknown lists and IDs that are not numbers are refused."""
    assert post(auth_client, kind, order) == 400


def test_requires_login(client: FlaskClient, make_user, pin) -> None:
    """Anonymous visitors are sent to the login page."""
    pins = pin(PinnedGame, make_user(), 2)

    assert post(client, "games", pins[::-1]) == 302
    assert all(row.position is None for row in PinnedGame.query)


def test_profile_shows_stored_order(
    auth_client, auth_user, make_title, make_pinned_game, db_session
) -> None:
    """The profile page lists the pins by position."""
    pins = [
        make_pinned_game(user=auth_user, title=make_title(name=name))
        for name in ("Alpha", "Bravo")
    ]
    db_session.commit()
    post(auth_client, "games", [pins[1].id, pins[0].id])

    page = auth_client.get("/profile/testuser").get_data(as_text=True)

    assert page.index("Bravo") < page.index("Alpha")


@pytest.mark.parametrize(("count", "expected"), [(1, 0), (2, 2)])
def test_owner_gets_handles_for_several_items(
    count: int, expected: int, auth_client, auth_user, pin, db_session
) -> None:
    """A single item cannot be reordered."""
    pin(PinnedGame, auth_user, count)
    db_session.commit()

    page = auth_client.get("/profile/testuser/edit").get_data(as_text=True)

    assert page.count('aria-label="Reorder ') == expected


def test_profile_has_no_controls(
    auth_client, auth_user, pin, db_session
) -> None:
    """The showcase is only edited on the edit profile page."""
    pin(PinnedGame, auth_user, 2)
    pin(PinnedAchievement, auth_user, 2)
    db_session.commit()

    page = auth_client.get("/profile/testuser").get_data(as_text=True)

    assert "data-drag-handle" not in page
    assert "data-reorder" not in page
    assert "from showcase" not in page
    assert "showcase-order.js" not in page


def test_edit_page_has_controls(
    auth_client, auth_user, pin, db_session
) -> None:
    """Each pin can be removed, and the script for reordering is loaded."""
    pin(PinnedGame, auth_user, 2)
    pin(PinnedAchievement, auth_user, 1)
    db_session.commit()

    page = auth_client.get("/profile/testuser/edit").get_data(as_text=True)

    assert page.count('aria-label="Remove ') == 3
    assert page.count('data-remove-url="/showcase/remove"') == 2
    # The script for removing uses the other one.
    assert (
        0 < page.index("showcase-order.js") < page.index("showcase-remove.js")
    )
    assert "data-showcase-empty hidden" in page
    # An error about removing must not move the buttons.
    assert page.rindex('aria-label="Remove ') < page.index("data-remove-status")
    # Removing an item leads back to the edit page.
    assert page.count('name="redirect_url" value="/profile/testuser/edit"') == 3


def test_visitors_get_no_handles(
    client: FlaskClient, make_user, pin, db_session
) -> None:
    """Only the owner can reorder a showcase."""
    owner = make_user()
    pin(PinnedGame, owner, 2)
    db_session.commit()

    page = client.get(f"/profile/{owner.username}").get_data(as_text=True)

    assert "data-drag-handle" not in page
    assert "showcase-order.js" not in page


def test_message_is_above_the_lists(
    auth_client, auth_user, pin, db_session
) -> None:
    """It can only stay in view while scrolling if the lists come after it."""
    pin(PinnedGame, auth_user, 2)
    pin(PinnedAchievement, auth_user, 2)
    db_session.commit()

    page = auth_client.get("/profile/testuser/edit").get_data(as_text=True)

    assert page.count("data-reorder-status") == 1
    message = page.index("data-reorder-status")
    assert message < page.index('data-reorder="games"')
    assert message < page.index('data-reorder="achievements"')


@pytest.mark.parametrize("table", ["pinned_games", "pinned_achievements"])
def test_position_is_added_to_existing_tables(table: str) -> None:
    """Databases made before reordering get the new column."""
    engine = create_engine("sqlite://")
    with engine.connect() as connection:
        connection.exec_driver_sql(f"CREATE TABLE {table} (id INTEGER)")

        _add_columns(connection, table, _NEW_PIN_COLUMNS)
        _add_columns(connection, table, _NEW_PIN_COLUMNS)

        columns = [c["name"] for c in inspect(connection).get_columns(table)]
    assert columns == ["id", "position"]
