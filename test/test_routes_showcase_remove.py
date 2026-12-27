"""Tests for :mod:`src.routes.showcase_remove`."""

from __future__ import annotations

import pytest
from flask.testing import FlaskClient

from src.models.pinned_achievement import PinnedAchievement
from src.models.pinned_game import PinnedGame


@pytest.fixture(params=["games", "achievements"])
def kind(request: pytest.FixtureRequest) -> str:
    """The list that a test is about."""
    return request.param


@pytest.fixture()
def model(kind: str) -> type:
    """The model of the pins in the list."""
    return {"games": PinnedGame, "achievements": PinnedAchievement}[kind]


@pytest.fixture()
def make_pin(kind: str, make_pinned_game, make_pinned_achievement):
    """The factory for the pins in the list."""
    return {
        "games": make_pinned_game,
        "achievements": make_pinned_achievement,
    }[kind]


def post(client: FlaskClient, kind: str, pin_id: object) -> int:
    """Ask for the removal of a pin and return the status code."""
    data = {"kind": kind, "id": str(pin_id)}
    return client.post("/showcase/remove", data=data).status_code


def test_removes_only_that_pin(
    kind, model, make_pin, auth_client, auth_user, db_session
) -> None:
    """The other pins stay, and no message is left for the next page."""
    gone, kept = (make_pin(user=auth_user).id for _ in range(2))
    db_session.commit()

    assert post(auth_client, kind, gone) == 204
    assert [pin.id for pin in model.query] == [kept]
    with auth_client.session_transaction() as session:
        assert "_flashes" not in session


def test_removing_twice_succeeds(
    kind, make_pin, auth_client, auth_user, db_session
) -> None:
    """Another tab may have removed the pin already."""
    pin_id = make_pin(user=auth_user).id
    db_session.commit()

    assert post(auth_client, kind, pin_id) == 204
    assert post(auth_client, kind, pin_id) == 204


def test_pins_of_others_are_kept(
    kind, model, make_pin, make_user, auth_client, db_session
) -> None:
    """Nobody can change the showcase of another user."""
    pin_id = make_pin(user=make_user()).id
    db_session.commit()

    post(auth_client, kind, pin_id)

    assert model.query.count() == 1


def test_requires_login(kind, model, make_pin, client, db_session) -> None:
    """Anonymous visitors are sent to the login page."""
    pin_id = make_pin().id
    db_session.commit()

    assert post(client, kind, pin_id) == 302
    assert model.query.count() == 1


@pytest.mark.parametrize(
    ("name", "pin_id"),
    [("guides", 1), ("", 1), ("games", ""), ("games", "a"), ("games", 2**63)],
)
def test_rejects_malformed_requests(name, pin_id, auth_client) -> None:
    """Unknown lists and IDs that cannot exist are refused."""
    assert post(auth_client, name, pin_id) == 400
