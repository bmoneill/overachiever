"""
Tests for images that fail to load.

``src/static/js/thumb-fallback.js`` runs in Node.js, on the stand-in for a page
in ``thumb_fallback_page.js``.
"""

from __future__ import annotations

import re

from flask.testing import FlaskClient
from page_scripts import run_scripts

IMAGE = ["img", "thumb avatar", "", None]


def run(*steps: list) -> list[list]:
    """Return the elements on the page after ``steps``."""
    page = run_scripts(
        "thumb_fallback_page.js", list(steps), "thumb-fallback.js"
    )
    return page["shown"]


def _letter(letter: str) -> list:
    """Return what is shown in place of a missing image."""
    return ["span", "thumb avatar", letter, "true"]


def test_images_that_failed_before_the_script_was_loaded() -> None:
    """The others are left alone, including those that are not loaded yet."""
    shown = run(
        ["add", "A", "failed"],
        ["add", "B", "loaded"],
        ["add", "C", "loading"],
        ["load"],
    )

    assert shown == [_letter("A"), IMAGE, IMAGE]


def test_images_that_fail_later() -> None:
    """This includes images that were added to the page later."""
    shown = run(
        ["add", "A", "loading"],
        ["load"],
        ["add", "B", "loading"],
        ["fail", 0],
        ["fail", 1],
    )

    assert shown == [_letter("A"), _letter("B")]


def test_other_images_are_left_alone() -> None:
    """Only covers, icons and avatars have such a letter."""
    assert run(["add", None, "failed"], ["load"], ["fail", 0]) == [IMAGE]


def test_pages_offer_the_letter(
    client: FlaskClient, db_session, make_title, make_achievement
) -> None:
    """It is the same one as for games that have no image at all."""
    for name, image_url in (("&more", "/static/img/x"), ("zero", None)):
        title = make_title(name=name, platform=1, image_url=image_url)
        make_achievement(title=title)
    db_session.commit()

    page = client.get("/games").text

    assert re.findall(r'data-letter="([^"]*)"', page) == ["&amp;"]
    assert re.findall(r'aria-hidden="true">(\w)</span>', page) == ["Z"]
    assert "js/thumb-fallback.js" in page
