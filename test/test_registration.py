"""Tests for creating accounts, and for unverified accounts that expire."""

from __future__ import annotations

from datetime import datetime
from typing import Callable

import pytest

from src.helpers import account_tokens
from src.helpers.registration import (
    RegistrationError,
    check_details,
    create_user,
)
from src.models import db
from src.models.account_token import AccountToken
from src.models.email_verification_token import EmailVerificationToken
from src.models.guide import Guide
from src.models.user import User
from src.models.user_follow import UserFollow

_PAST = datetime(2000, 1, 1)


@pytest.fixture()
def squatter(db_session, make_user) -> User:
    """An account that was never verified, and whose link has expired."""
    user = make_user(username="Owner", email="Owner@example.com")
    EmailVerificationToken.create_for_user(user.id).expires_at = _PAST
    db_session.commit()
    return user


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


class TestExpiry:
    """Unverified accounts make way for others once their link expired."""

    @pytest.mark.parametrize(
        ("username", "email"),
        [("owner", "new@example.com"), ("new", "owner@example.com")],
    )
    def test_name_and_address_can_be_used_again(
        self, db_session, squatter: User, username: str, email: str
    ) -> None:
        """Regression test: they were taken forever."""
        old_id = squatter.id
        user = create_user(username, email, "password")
        db_session.commit()

        assert [u.id for u in User.query] == [user.id]
        assert user.id != old_id
        assert EmailVerificationToken.query.count() == 0

    def test_not_before_the_link_expires(self, db_session, make_user) -> None:
        """New users have the time that the email promises."""
        user = make_user(username="ben")
        EmailVerificationToken.create_for_user(user.id)
        db_session.commit()

        with pytest.raises(RegistrationError):
            create_user("ben", "new@example.com", "password")

    def test_not_while_the_owner_resets_the_password(
        self, db_session, squatter: User
    ) -> None:
        """That link verifies the account too."""
        account_tokens.create(
            squatter.id, account_tokens.PASSWORD_RESET, squatter.email
        )
        db_session.commit()

        with pytest.raises(RegistrationError):
            create_user("owner", "new@example.com", "password")
        assert AccountToken.query.count() == 1

    def test_verified_accounts_stay(self, db_session, squatter: User) -> None:
        """Whatever else is true for them."""
        squatter.email_verified = True
        db_session.commit()

        with pytest.raises(RegistrationError):
            create_user("owner", "new@example.com", "password")

    @pytest.mark.parametrize(
        "add",
        [
            lambda user: setattr(user, "steam_id", "1"),
            lambda user: setattr(user, "bio", "Hi"),
            lambda user: db.session.add(
                Guide(
                    url="https://a.example",
                    platform_id=1,
                    title_id="1",
                    user_id=user.id,
                )
            ),
            lambda user: db.session.add(
                UserFollow(follower_id=user.id, followed_id=1)
            ),
        ],
    )
    def test_accounts_with_data_stay(
        self, db_session, squatter: User, add: Callable[[User], None]
    ) -> None:
        """They were used before addresses had to be verified."""
        add(squatter)
        db_session.commit()

        with pytest.raises(RegistrationError):
            create_user("owner", "new@example.com", "password")
        assert User.query.count() == 1

    def test_followers_do_not_keep_an_account(
        self, db_session, squatter: User, make_user
    ) -> None:
        """Anyone can follow it, and must not follow the next owner."""
        fan = make_user(email_verified=True)
        db_session.add(UserFollow(follower_id=fan.id, followed_id=squatter.id))
        db_session.commit()

        create_user("owner", "new@example.com", "password")
        assert UserFollow.query.count() == 0

    def test_nothing_is_deleted_if_the_other_name_is_taken(
        self, db_session, squatter: User, make_user
    ) -> None:
        """The attempt failed, so it must not change anything."""
        make_user(email="taken@example.com", email_verified=True)
        db_session.commit()

        with pytest.raises(RegistrationError):
            create_user("owner", "taken@example.com", "password")
        assert User.query.filter_by(username="Owner").count() == 1
