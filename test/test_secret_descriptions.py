"""Tests that game pages do not spoil secret achievements."""

from __future__ import annotations

from flask.testing import FlaskClient

from src.helpers.platform import PLATFORM_PSN


def test_locked_secret_is_hidden_and_unlocked_one_shown(
    client: FlaskClient,
    db_session,
    make_user,
    make_title,
    make_achievement,
    make_user_achievement,
) -> None:
    """Only a player who unlocked a secret sees its real description."""
    title = make_title(platform=PLATFORM_PSN, platform_title_id="T1")
    achievement = make_achievement(
        title=title,
        description="The butler did it",
        locked_description="Hidden trophy",
    )
    make_user(username="newbie")
    make_user_achievement(
        user=make_user(username="veteran"), achievement=achievement
    )
    db_session.commit()

    locked = client.get("/games/newbie/psn/T1").get_data(as_text=True)
    unlocked = client.get("/games/veteran/psn/T1").get_data(as_text=True)

    assert "Hidden trophy" in locked
    assert "butler" not in locked
    assert "The butler did it" in unlocked
