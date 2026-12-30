"""Tests for :mod:`src.helpers.registration`."""

from __future__ import annotations

import pytest

from src.helpers.registration import (
    RegistrationError,
    check_details,
    create_user,
)
from src.models.user import User


class TestCheckDetails:
    """Tests for :func:`check_details`."""

    @pytest.mark.parametrize(
        ("username", "email", "password", "message"),
        [
            ("a.b", "a@example.com", "long enough", "Usernames can be"),
            ("ben", "notanemail", "long enough", "valid email address"),
            ("ben", "a@example.com", "2 short", "at least 8 characters"),
        ],
    )
    def test_rules(
        self, username: str, email: str, password: str, message: str
    ) -> None:
        """Regression test: the server accepted any password and address."""
        with pytest.raises(RegistrationError, match=message):
            check_details(username, email, password)

    def test_address_is_normalized(self) -> None:
        """The address is returned as it has to be stored."""
        address = check_details("ben", "a@bücher.example", "12345678")
        assert address == "a@xn--bcher-kva.example"


class TestCreateUser:
    """Tests for :func:`create_user`."""

    @pytest.mark.parametrize(
        ("username", "email"),
        [
            ("BEN", "other@example.com"),
            ("other", "BEN@Example.com"),
        ],
    )
    def test_case_does_not_make_names_unique(
        self, db_session, make_user, username: str, email: str
    ) -> None:
        """Regression test: ``Ben`` could be impersonated by ``ben``."""
        make_user(username="Ben", email="ben@example.com", email_verified=True)
        db_session.commit()

        with pytest.raises(RegistrationError, match="already taken"):
            create_user(username, email, "password")
        assert User.query.count() == 1

    def test_case_is_kept(self, db_session) -> None:
        """Names are shown as their owner has written them."""
        create_user("Ben", "Ben@example.com", "password")
        db_session.commit()

        user = User.query.one()
        assert (user.username, user.email) == ("Ben", "Ben@example.com")
        assert not user.email_verified
