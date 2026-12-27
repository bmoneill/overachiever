"""
Tests for ``src/static/js/showcase-remove.js``.

They run the script in Node.js, together with ``showcase-order.js``, on the
stand-in for the edit profile page in ``showcase_order_page.js``.  Its lists
hold the pins 1 to 4.
"""

from __future__ import annotations

from typing import Any

import pytest
from page_scripts import run_scripts

REMOVE_2 = [["remove", "games", "2"]]
OK = [["respond", 204]]


def run(steps: list[list]) -> dict[str, Any]:
    """Return the requests that ``steps`` lead to, and what is shown then."""
    return run_scripts(
        "showcase_order_page.js",
        steps,
        "showcase-order.js",
        "showcase-remove.js",
    )


def sent(steps: list[list]) -> list[str]:
    """Return the order or the removed pin of each request, e.g. ``"-2"``."""
    return [
        f"-{request['id']}"
        if request["url"] == "/remove"
        else "".join(request["order"])
        for request in run(steps)["requests"]
    ]


def remove_all(kind: str) -> list[list]:
    """Return the steps that remove every item of a list."""
    return [step for pin in "1234" for step in (["remove", kind, pin], OK[0])]


def test_item_is_removed_once_the_server_has_done_so() -> None:
    """The row stays until then, and the result is announced."""
    before = run(REMOVE_2)
    after = run(REMOVE_2 + OK)

    (request,) = before["requests"]
    assert request["url"] == "/remove"
    assert (request["kind"], request["id"]) == ("games", "2")
    assert request["keepalive"]
    assert before["lists"]["games"] == "1234"
    assert after["lists"] == {"games": "134", "achievements": "1234"}
    assert after["removeMessage"] == {
        "text": "Item 2 was removed from your showcase.",
        "classes": "visually-hidden",
    }
    assert not after["emptyShown"]


@pytest.mark.parametrize(
    "failure", [["respond", 500], ["respond", 0], ["disconnect"]]
)
def test_failure_keeps_the_item(failure: list) -> None:
    """The item can be removed again, which takes the message away."""
    failed = run(REMOVE_2 + [failure])
    retried = run(REMOVE_2 + [failure] + REMOVE_2 + OK)

    assert failed["lists"]["games"] == "1234"
    assert failed["removeMessage"] == {
        "text": "Could not remove Item 2. Try again.",
        "classes": "flash error remove-error",
    }
    assert retried["lists"]["games"] == "134"
    assert retried["removeMessage"]["classes"] == "visually-hidden"


def test_impatient_clicks_send_one_request() -> None:
    """Only the first click on a button counts."""
    assert sent(REMOVE_2 * 3 + OK) == ["-2"]


def test_requests_wait_for_each_other() -> None:
    """The server never sees an order that does not match its pins."""
    move = [["press", "games", "1", "ArrowDown"]]

    # Removed while an order is being saved.
    assert sent(move + REMOVE_2) == ["2134"]
    assert sent(move + REMOVE_2 + OK) == ["2134", "-2"]
    # Moved while an item is being removed.
    assert sent(REMOVE_2 + move) == ["-2"]
    assert sent(REMOVE_2 + move + OK) == ["-2", "134"]
    # The item is still there if that failed.
    assert sent(REMOVE_2 + move + [["respond", 500]]) == ["-2", "2134"]


def test_leaving_the_page_sends_what_is_waiting() -> None:
    """A removal is not lost, nor sent twice."""
    steps = [["press", "games", "1", "ArrowDown"]] + REMOVE_2 + [["leave"]]

    assert sent(steps) == ["2134", "-2"]
    assert sent(steps + OK * 2) == ["2134", "-2"]


@pytest.mark.parametrize(
    ("end", "expected"), [("escape", "134"), ("release", "341")]
)
def test_removal_during_a_drag(end: str, expected: str) -> None:
    """The removed item does not come back when the drag ends."""
    drag = [["grab", "games", "1"], ["dragTo", 4]]
    steps = REMOVE_2 + drag + OK + [["dragTo", 3], [end]]

    assert run(steps)["lists"]["games"] == expected


def test_removal_of_the_dragged_item() -> None:
    """The drag ends, and the other items are where they were."""
    steps = REMOVE_2 + [["grab", "games", "2"], ["dragTo", 4]] + OK
    result = run(steps + [["dragTo", 1], ["release"]])

    assert result["lists"]["games"] == "134"
    assert len(result["requests"]) == 1


def test_last_item_cannot_be_reordered() -> None:
    """The handle goes away once there is nothing to swap places with."""
    three = remove_all("games")[:-2]

    assert run(three[:-2])["withoutHandle"] == []
    assert run(three)["withoutHandle"] == ["4"]


def test_empty_showcase_says_so() -> None:
    """The hint appears once both lists are gone."""
    games = remove_all("games")
    one_list = run(games)
    none = run(games + remove_all("achievements"))

    assert one_list["lists"] == {"games": None, "achievements": "1234"}
    assert not one_list["emptyShown"]
    assert none["lists"] == {"games": None, "achievements": None}
    assert none["emptyShown"]


@pytest.mark.parametrize(
    ("steps", "expected"),
    [
        (REMOVE_2 + OK, "3"),
        ([["remove", "games", "4"]] + OK, "3"),
        (remove_all("games"), "1"),
        (remove_all("games") + remove_all("achievements"), "empty"),
        (REMOVE_2 + [["focusElsewhere"]] + OK, None),
    ],
    ids=["next", "previous", "other list", "hint", "elsewhere"],
)
def test_focus_moves_on(steps: list[list], expected: str | None) -> None:
    """It goes to a nearby button, unless it has left the removed item."""
    assert run(steps)["focus"] == expected
