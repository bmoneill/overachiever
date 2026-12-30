"""
Tests for ``src/static/js/guide-rating.js``.

They run the script in Node.js, on the stand-in for a page with one guide in
``guide_rating_page.js``.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from page_scripts import run_scripts

UP = ["press", "up"]
SAVED = ["respond", 200, {"up": 3, "down": 1, "user_vote": True}]
FAILURE = "Could not save your rating. Try again."


def run(*steps: list) -> dict[str, Any]:
    """Return the requests that ``steps`` lead to, and what is shown then."""
    return run_scripts("guide_rating_page.js", list(steps), "guide-rating.js")


def test_vote_is_shown() -> None:
    """The counts and the pressed button come from the server."""
    page = run(UP, SAVED)

    (request,) = page["requests"]
    assert request["url"] == "/api/guides/5/rate"
    assert json.loads(request["body"]) == {"rating": True}
    assert page["counts"] == ["3", "1"]
    assert page["pressed"] == ["up"]
    assert page["message"] == ""


@pytest.mark.parametrize(
    "answer", [["respond", 500], ["respond", 200], ["disconnect"]]
)
def test_failure_is_shown(answer: list) -> None:
    """Regression test: nothing happened."""
    page = run(UP, answer)

    assert page["message"] == FAILURE
    assert page["counts"] == ["0", "0"]
    assert page["pressed"] == []


def test_expired_login() -> None:
    """Regression test: nothing happened.  The link leads back to the page."""
    page = run(UP, ["respond", 401])

    assert page["message"] == "Your login has expired. Log in"
    assert page["link"] == "/login?next=/here"


def test_message_goes_away() -> None:
    """It is about the last attempt only."""
    assert run(UP, ["disconnect"], UP)["message"] == ""
    assert run(UP, ["disconnect"], UP, SAVED)["message"] == ""
