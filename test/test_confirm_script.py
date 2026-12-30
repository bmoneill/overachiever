"""Tests for ``src/static/js/confirm.js``, and for the button that uses it."""

from __future__ import annotations

from flask.testing import FlaskClient
from page_scripts import run_scripts


def test_form_is_only_sent_after_a_yes() -> None:
    """Buttons without a question submit their form as usual."""
    page = run_scripts(
        "confirm_page.js",
        [["Sure?", True], ["Really?", False], [None, False]],
        "confirm.js",
    )

    assert page == {"asked": ["Sure?", "Really?"], "sent": [True, False, True]}


def test_unlinking_asks_first(auth_client: FlaskClient, db_session) -> None:
    """The question is an attribute, since inline scripts are blocked."""
    auth_client._user.steam_id = "1"
    db_session.commit()

    page = auth_client.get("/settings").text

    assert 'data-confirm="Unlink your Steam account?"' in page
    assert "/static/js/confirm.js" in page
