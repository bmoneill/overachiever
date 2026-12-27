"""
Tests for ``src/static/js/profile-picture.js``.

They run the script in Node.js, on the stand-in for the edit profile page in
``profile_picture_page.js``.
"""

from __future__ import annotations

from typing import Any

import pytest
from page_scripts import run_scripts

SAVE = [["choose", "steam"], ["save"]]
SAVED = ["Profile picture updated!", "flash success"]
FAILED = ["Could not save your picture. Try again.", "flash error"]


def run(steps: list[list]) -> dict[str, Any]:
    """Return the requests that ``steps`` lead to, and what is shown then."""
    return run_scripts("profile_picture_page.js", steps, "profile-picture.js")


def test_form_is_sent_and_shows_that() -> None:
    """The choice cannot be changed until there is an answer."""
    page = run(SAVE)

    assert page["requests"] == [
        {"url": "/profile-picture", "method": "POST", "body": "platform=steam"}
    ]
    assert page["button"] == "Saving…"
    assert page["choicesDisabled"]


def test_answer_replaces_the_form() -> None:
    """The new form has the current picture, and the message is shown."""
    page = run(SAVE + [["answer", "new", [SAVED]]])

    assert page["form"] == "new"
    assert page["messages"] == [SAVED]
    assert page["button"] == "Save picture"
    assert not page["choicesDisabled"]


@pytest.mark.parametrize(
    "failure", [["refuse"], ["disconnect"], ["answer", None, []]]
)
def test_failure_keeps_the_form(failure: list) -> None:
    """It can be sent again, which takes the message away."""
    failed = run(SAVE + [failure])
    again = run(SAVE + [failure, ["save"]])

    assert failed["form"] == "old"
    assert failed["messages"] == [FAILED]
    assert failed["button"] == "Save picture"
    assert not failed["choicesDisabled"]
    assert again["messages"] == []
    assert again["requests"][0] == again["requests"][1]


def test_expired_login_is_explained() -> None:
    """The login page has no such form, but says what to do."""
    message = ["Please log in to access this page.", "flash error"]

    page = run(SAVE + [["answer", None, [message]]])

    assert page["form"] == "old"
    assert page["messages"] == [message]
    assert page["button"] == "Save picture"


def test_impatient_clicks_send_one_request() -> None:
    """The form can be sent again once there is an answer."""
    impatient = SAVE + [["save"]]
    later = SAVE + [["answer", "new", [SAVED]], ["save"]]

    assert len(run(impatient)["requests"]) == 1
    assert len(run(later)["requests"]) == 2


@pytest.mark.parametrize(
    ("steps", "expected"),
    [
        (SAVE, "button"),
        ([["choose", "steam"], ["pressEnter"]], "button"),
        (SAVE + [["writeBio"]], "textarea"),
    ],
    ids=["button", "choice", "elsewhere"],
)
def test_focus_is_kept(steps: list[list], expected: str) -> None:
    """It stays in the form, unless the user has left it."""
    assert run(steps + [["answer", "new", [SAVED]]])["focus"] == expected
