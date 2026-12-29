"""Tests for the limit on the length of a bio."""

from __future__ import annotations

import pytest
from flask.testing import FlaskClient

from src.helpers.bio import MAX_BIO_LENGTH, normalise_bio

EDIT = "/profile/testuser/edit"


def test_normalise_bio() -> None:
    """Line breaks are one character, and the ends are trimmed."""
    assert normalise_bio(" a\r\nb\nc \r\n") == "a\nb\nc"


@pytest.mark.parametrize(
    "bio",
    ["x" * MAX_BIO_LENGTH, "x\r\n" * (MAX_BIO_LENGTH // 2)],
    ids=["one line", "many lines"],
)
def test_longest_bio_is_saved(
    bio: str, auth_client: FlaskClient, auth_user
) -> None:
    """Everything that fits into the field is accepted."""
    response = auth_client.post(EDIT, data={"bio": bio})

    assert response.status_code == 302
    assert auth_user.bio == bio.replace("\r\n", "\n").strip()


def test_longer_bio_is_refused(
    auth_client: FlaskClient, auth_user, db_session
) -> None:
    """Nothing is saved, and the form still holds what was entered."""
    auth_user.bio = "Before"
    auth_user.display_gamertags = False
    db_session.commit()
    bio = "x" * (MAX_BIO_LENGTH + 1)

    page = auth_client.post(
        EDIT, data={"bio": bio, "display_gamertags": "on"}
    ).get_data(as_text=True)
    db_session.expire_all()

    assert "Your bio can&#39;t be longer than 500 characters." in page
    assert f"{bio}</textarea" in page
    assert "checked" in page.split('name="display_gamertags"')[1][:60]
    assert auth_user.bio == "Before"
    assert auth_user.display_gamertags is False


def test_field_has_the_same_limit(auth_client: FlaskClient) -> None:
    """The browser stops at the length that the server accepts."""
    page = auth_client.get(EDIT).get_data(as_text=True)

    assert f'maxlength="{MAX_BIO_LENGTH}"' in page


@pytest.mark.parametrize("path", ["/profile/ann/followers", "/search?q=ben_x"])
def test_lists_shorten_bios(
    path: str, client: FlaskClient, make_user, make_user_follow, db_session
) -> None:
    """A bio from before the limit does not bloat the pages of others."""
    ben = make_user(
        username="ben_x", bio="Hi! " + "x" * 5000, email_verified=True
    )
    make_user_follow(follower=ben, followed=make_user(username="ann"))
    db_session.commit()

    page = client.get(path).get_data(as_text=True)

    assert "Hi! xxx" in page
    assert "x" * 200 not in page


def test_lists_show_short_bios_in_full(
    client: FlaskClient, make_user, db_session
) -> None:
    """A missing bio is pointed out."""
    make_user(username="ben_x", bio="<b>Hi</b> & bye", email_verified=True)
    make_user(username="ben_y", email_verified=True)
    db_session.commit()

    page = client.get("/search?q=ben").get_data(as_text=True)

    assert "&lt;b&gt;Hi&lt;/b&gt; &amp; bye</p>" in page
    assert "No bio yet</p>" in page
