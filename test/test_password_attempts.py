"""Tests for :mod:`src.helpers.password_attempts` and the forms it protects."""

from __future__ import annotations

import re
from collections.abc import Iterator
from types import SimpleNamespace

import pytest
from flask import Flask, g
from flask.testing import FlaskClient
from werkzeug.security import generate_password_hash

from src.helpers import rate_limit
from src.helpers.password_attempts import (
    MAX_PER_ACCOUNT,
    MAX_PER_ADDRESS,
    MAX_PER_ADDRESS_AND_ACCOUNT,
    WINDOW,
    allow_login,
    allow_password_prompt,
)
from src.models.rate_limit_counter import RateLimitCounter
from src.models.user import User


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """Replace the clock with one that only moves when told to."""
    fake = SimpleNamespace(now=1000 * WINDOW)
    monkeypatch.setattr(
        rate_limit, "time", SimpleNamespace(time=lambda: fake.now)
    )
    return fake


@pytest.fixture()
def behind_proxy(route_app: Flask) -> Iterator[None]:
    """Trust one proxy, so that the tests can choose their address."""
    route_app.config["TRUSTED_PROXY_COUNT"] = 1
    yield
    route_app.config["TRUSTED_PROXY_COUNT"] = 0


def _allowed(app: Flask, address: str, username: str, count: int) -> int:
    """Return how many of ``count`` logins from one address may proceed."""
    with app.test_request_context(headers={"X-Forwarded-For": address}):
        return [allow_login(username) for _ in range(count)].count(True)


@pytest.mark.usefixtures("db_session", "behind_proxy")
class TestKnownAddress:
    """Limits if visitors can be told apart."""

    def test_guessing_one_password(self, route_app: Flask) -> None:
        """One client gets a few attempts, however it writes the name."""
        limit = MAX_PER_ADDRESS_AND_ACCOUNT
        assert _allowed(route_app, "1.1.1.1", "ben", 100) == limit
        assert _allowed(route_app, "1.1.1.1", "BEN", 5) == 0

    def test_stranger_does_not_lock_out_the_owner(
        self, route_app: Flask
    ) -> None:
        """Attempts that are refused do not count for the account."""
        _allowed(route_app, "1.1.1.1", "ben", 10 * MAX_PER_ACCOUNT)
        assert _allowed(route_app, "2.2.2.2", "ben", 1) == 1

    def test_guessing_for_many_accounts(self, route_app: Flask) -> None:
        """Trying one password for each account does not help."""
        allowed = [
            _allowed(route_app, "1.1.1.1", f"user{i}", 1)
            for i in range(MAX_PER_ADDRESS + 10)
        ]
        assert sum(allowed) == MAX_PER_ADDRESS
        assert _allowed(route_app, "2.2.2.2", "user1", 1) == 1

    def test_guessing_from_many_addresses(self, route_app: Flask) -> None:
        """The account as a whole is protected as well."""
        allowed = [
            _allowed(route_app, f"1.1.1.{i}", "ben", 5) for i in range(20)
        ]
        assert sum(allowed) == MAX_PER_ACCOUNT


@pytest.mark.usefixtures("db_session")
class TestUnknownAddress:
    """Limits behind a proxy that the operator did not configure."""

    def test_one_visitor_does_not_lock_out_everybody(
        self, route_app: Flask
    ) -> None:
        """All visitors seem to have the address of the proxy."""
        for i in range(MAX_PER_ADDRESS + 10):
            _allowed(route_app, "1.1.1.1", f"user{i}", 20)
        assert _allowed(route_app, "2.2.2.2", "ben", 1) == 1

    def test_accounts_are_still_protected(self, route_app: Flask) -> None:
        """The lower limit then applies to all clients together."""
        allowed = [
            _allowed(route_app, f"1.1.1.{i}", "ben", 5) for i in range(20)
        ]
        assert sum(allowed) == MAX_PER_ADDRESS_AND_ACCOUNT


@pytest.mark.usefixtures("db_session")
def test_limit_ends_with_the_window(
    route_app: Flask, clock: SimpleNamespace
) -> None:
    """Nobody is locked out for long."""
    _allowed(route_app, "1.1.1.1", "ben", 100)
    clock.now += WINDOW
    assert _allowed(route_app, "1.1.1.1", "ben", 1) == 1


@pytest.mark.usefixtures("db_session")
def test_failed_logins_do_not_block_prompts(route_app: Flask) -> None:
    """Strangers can only make logins fail."""
    with route_app.test_request_context():
        for _ in range(100):
            allow_login("ben")
        assert allow_password_prompt(1)


@pytest.mark.usefixtures("db_session")
def test_entered_username_is_not_stored(route_app: Flask) -> None:
    """It could be a password that was entered in the wrong field."""
    _allowed(route_app, "1.1.1.1", "hunter2", 1)
    assert not any("hunter2" in row.key for row in RateLimitCounter.query)


class TestForms:
    """The routes use the limits."""

    def test_login(self, client: FlaskClient, db_session, make_user) -> None:
        """Regression test: passwords could be guessed without a limit."""
        make_user(
            username="ben",
            password_hash=generate_password_hash("correct horse"),
            email_verified=True,
        )
        db_session.commit()
        for _ in range(MAX_PER_ADDRESS_AND_ACCOUNT):
            page = client.post(
                "/login",
                data={"username": "ben", "password": "wrong"},
                follow_redirects=True,
            )
            assert "Invalid username or password." in page.text

        page = client.post(
            "/login",
            data={"username": "ben", "password": "correct horse"},
            follow_redirects=True,
        )
        assert "Too many attempts. Please try again in 15 minutes." in page.text
        assert client.get("/settings").status_code == 302

    def test_unknown_username_gets_the_same_answer(
        self, client: FlaskClient, db_session
    ) -> None:
        """The limit does not tell which accounts exist."""
        pages = [
            client.post(
                "/login",
                data={"username": "nobody", "password": "wrong"},
                follow_redirects=True,
            ).text
            for _ in range(MAX_PER_ADDRESS_AND_ACCOUNT + 1)
        ]
        assert "Too many attempts." not in pages[-2]
        assert "Too many attempts." in pages[-1]

    @pytest.mark.parametrize(
        ("url", "field"),
        [
            ("/settings/delete-account", "password"),
            ("/settings/password", "current_password"),
            ("/settings/email", "password"),
        ],
    )
    def test_prompts(
        self, auth_client: FlaskClient, auth_user: User, url: str, field: str
    ) -> None:
        """Regression test: a found browser could be used for guessing."""
        token = re.search(
            r'name="csrf_token" value="([^"]+)"', auth_client.get(url).text
        )
        assert token is not None
        pages = []
        for i in range(MAX_PER_ADDRESS_AND_ACCOUNT + 1):
            g.pop("_login_user", None)
            guess = "testpass" if i == MAX_PER_ADDRESS_AND_ACCOUNT else "wrong"
            data = {
                "csrf_token": token.group(1),
                "email": "new@example.com",
                "password": "new password",
                field: guess,
            }
            pages.append(
                auth_client.post(url, data=data, follow_redirects=True).text
            )

        assert "Wrong password." in pages[-2]
        assert "Too many attempts." in pages[-1]
        user = User.query.one()
        assert user.email == "testuser@example.com"
        assert user.password_hash == auth_user.password_hash
