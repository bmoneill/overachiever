"""Tests for :mod:`scripts.manage_user`."""

from __future__ import annotations

from collections.abc import Iterator
from unittest.mock import patch

import pytest
from werkzeug.security import check_password_hash

from scripts import manage_user
from src.models.email_verification_token import EmailVerificationToken
from src.models.user import User


@pytest.fixture(autouse=True)
def _use_test_app(app, db_session) -> Iterator[None]:
    """Make the script use the database of the tests."""
    with patch.object(manage_user, "app", app):
        yield


def _create(username: str, email: str, *passwords: str) -> None:
    """Run the script and enter the passwords."""
    with patch.object(
        manage_user.getpass, "getpass", side_effect=list(passwords)
    ):
        manage_user.main(["create", username, email])


def test_created_user_can_log_in(client, capsys) -> None:
    """No email has to be verified first."""
    _create("Ben", "ben@example.com", "long enough", "long enough")

    user = User.query.one()
    assert (user.username, user.email) == ("Ben", "ben@example.com")
    assert check_password_hash(user.password_hash, "long enough")
    assert "Created: Ben" in capsys.readouterr().out
    response = client.post(
        "/login", data={"username": "ben", "password": "long enough"}
    )
    assert response.headers["Location"] == "/my-games"


@pytest.mark.parametrize(
    ("username", "email", "password", "message"),
    [
        ("a.b", "ben@example.com", "long enough", "Usernames can be"),
        ("ben", "notanemail", "long enough", "valid email address"),
        ("ben", "ben@example.com", "short", "at least 8 characters"),
        ("Taken", "ben@example.com", "long enough", "already taken"),
    ],
)
def test_rules_of_registration_apply(
    db_session,
    make_user,
    username: str,
    email: str,
    password: str,
    message: str,
) -> None:
    """The script does not create users that could not sign up."""
    make_user(username="taken", email_verified=True)
    db_session.commit()

    with pytest.raises(SystemExit, match=message):
        _create(username, email, password, password)
    assert User.query.count() == 1


def test_mistyped_password() -> None:
    """The password is not shown, so it has to be entered twice."""
    with pytest.raises(SystemExit, match="not the same"):
        _create("ben", "ben@example.com", "long enough", "long enuogh")
    assert User.query.count() == 0


def test_verify(db_session, make_user, capsys) -> None:
    """An existing user can log in, and the emailed link is gone."""
    user = make_user(username="Ben", email="ben@example.com")
    EmailVerificationToken.create_for_user(user.id)
    db_session.commit()

    manage_user.main(["verify", "ben"])

    assert User.query.one().email_verified
    assert EmailVerificationToken.query.count() == 0
    assert "Verified: Ben (ben@example.com)" in capsys.readouterr().out


def test_verify_unknown_user() -> None:
    """A typo is reported."""
    with pytest.raises(SystemExit, match="no user named nobody"):
        manage_user.main(["verify", "nobody"])
