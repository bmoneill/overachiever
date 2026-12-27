"""
Tests for ``src/static/js/showcase-order.js``.

They run the script in Node.js, on the stand-in for the profile page in
``showcase_order_page.js``.  Its lists hold the pins 1 to 4.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from nodejs_wheel import node

_TEST_DIR = Path(__file__).parent
_PAGE = _TEST_DIR / "showcase_order_page.js"
_SCRIPT = _TEST_DIR.parent / "src" / "static" / "js" / "showcase-order.js"

# Moves the first game down by one place, and then to the end.
ONE_MOVE = [["press", "games", "1", "ArrowDown"]]
THREE_MOVES = ONE_MOVE * 3


def run(steps: list[list]) -> dict[str, Any]:
    """Return the requests and the message that ``steps`` lead to."""
    result = node(
        [str(_PAGE), str(_SCRIPT), json.dumps(steps)],
        return_completed_process=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def orders(steps: list[list]) -> list[tuple[str, str]]:
    """Return the list and the order of each request, e.g. ``"2134"``."""
    return [
        (request["kind"], "".join(request["order"]))
        for request in run(steps)["requests"]
    ]


def test_a_move_is_saved_at_once() -> None:
    """The first request does not wait for anything."""
    assert orders(ONE_MOVE) == [("games", "2134")]


def test_only_the_newest_order_is_sent_next() -> None:
    """Moves made during a request are saved together once it is done."""
    assert orders(THREE_MOVES) == [("games", "2134")]
    assert orders(THREE_MOVES + [["respond", 204]] * 2) == [
        ("games", "2134"),
        ("games", "2341"),
    ]


def test_leaving_the_page_saves_the_newest_order() -> None:
    """Moves that wait for a request are not lost, nor sent twice."""
    steps = THREE_MOVES + [["leave"], ["respond", 204], ["respond", 204]]

    assert orders(steps) == [("games", "2134"), ("games", "2341")]
    assert all(request["keepalive"] for request in run(steps)["requests"])


def test_leaving_the_page_without_changes_sends_nothing() -> None:
    """An order that was already sent is not sent again."""
    assert orders([["leave"]]) == []
    assert orders(ONE_MOVE + [["leave"]]) == [("games", "2134")]


def test_both_lists_are_saved() -> None:
    """A waiting order of one list does not replace that of the other."""
    steps = THREE_MOVES + [["press", "achievements", "4", "ArrowUp"]]

    expected = [
        ("games", "2134"),
        ("games", "2341"),
        ("achievements", "1243"),
    ]
    assert orders(steps + [["respond", 204]] * 2) == expected
    assert orders(steps + [["leave"]]) == expected


def test_unfinished_drag_is_not_saved() -> None:
    """The order is that of the last move, not of a drag under way."""
    steps = THREE_MOVES + [["dragToEnd", "games", "2"], ["respond", 204]]

    assert orders(steps)[-1] == ("games", "2341")


@pytest.mark.parametrize(
    "failure", [["respond", 409], ["respond", 0], ["disconnect"]]
)
def test_failure_is_shown_until_an_order_is_saved(failure: list) -> None:
    """The message stays in view, and goes away once saving works again."""
    message = run(ONE_MOVE + [failure])["message"]

    assert message["text"].startswith("Could not save the new order.")
    assert message["classes"] == "flash error reorder-error"

    # The second move was waiting while the first one failed.
    steps = ONE_MOVE * 2 + [failure, ["respond", 204]]
    message = run(steps)["message"]

    assert message == {
        "text": "New order saved.",
        "classes": "visually-hidden",
    }
