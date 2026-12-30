"""Tests for :mod:`src.routes.change_email`."""

from __future__ import annotations

import re
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Callable
from unittest.mock import MagicMock, patch
from urllib.parse import urlsplit

import pytest
from flask import g
from flask.testing import FlaskClient
from werkzeug.test import TestResponse

from src.helpers import account_tokens, rate_limit
from src.models.account_token import AccountToken
from src.models.user import User
from src.routes.change_email import MAX_REQUESTS_PER_USER

_URL = "/settings/email"


@pytest.fixture(autouse=True)
def _frozen_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep each test within a single rate limit window."""
    monkeypatch.setattr(rate_limit, "time", SimpleNamespace(time=lambda: 0))


@pytest.fixture(autouse=True)
def mock_send() -> Iterator[MagicMock]:
    """Replace the function that sends the link."""
    with patch("src.routes.change_email.send_email_change_email") as mock:
        yield mock


@pytest.fixture(autouse=True)
def mock_notice() -> Iterator[MagicMock]:
    """Replace the function that writes to the previous address."""
    with patch("src.routes.change_email.send_email_changed_notice") as mock:
        yield mock


def _submit(client: FlaskClient, path: str, **fields: str) -> TestResponse:
    """Open the page at ``path`` and submit its form."""
    token = re.search(
        r'name="csrf_token" value="([^"]+)"', client.get(path).text
    )
    assert token is not None
    return client.post(
        path,
        data={"csrf_token": token.group(1), **fields},
        follow_redirects=True,
    )


def _request_change(
    client: FlaskClient, email: str, password: str = "testpass"
) -> TestResponse:
    """Submit the form for a new address."""
    return _submit(client, _URL, email=email, password=password)


def _link(mock_send: MagicMock) -> str:
    """Return the path of the last link that was sent."""
    return urlsplit(mock_send.call_args.args[2]).path


def test_settings_link_to_it(auth_client: FlaskClient) -> None:
    """Users find the page and see their address."""
    page = auth_client.get("/settings").text
    assert f'href="{_URL}"' in page
    assert "testuser@example.com" in page


def test_address_changes_once_confirmed(
    auth_client: FlaskClient,
    auth_user: User,
    mock_send: MagicMock,
    mock_notice: MagicMock,
    db_session,
) -> None:
    """The link is sent to the new address, a notice to the previous one."""
    page = _request_change(auth_client, "New@bücher.example")
    assert "sent a link to New@xn--bcher-kva.example" in page.text
    assert mock_send.call_args.args[0] == "New@xn--bcher-kva.example"

    path = _link(mock_send)
    assert "New@xn--bcher-kva.example" in auth_client.get(path).text
    assert auth_user.email == "testuser@example.com"
    account_tokens.create(
        auth_user.id, account_tokens.PASSWORD_RESET, "testuser@example.com"
    )
    db_session.commit()

    page = _submit(auth_client, path)

    assert "Your email address has been changed." in page.text
    assert auth_user.email == "New@xn--bcher-kva.example"
    # Including a password reset that was sent to the previous address.
    assert AccountToken.query.count() == 0
    mock_notice.assert_called_once_with("testuser@example.com", "testuser")


@pytest.mark.parametrize(
    ("email", "password", "message"),
    [
        ("new@example.com", "wrong", "Wrong password."),
        ("notanemail", "testpass", "valid email address"),
        ("testuser@example.com", "testpass", "your email address already"),
    ],
)
def test_refused_requests(
    auth_client: FlaskClient,
    mock_send: MagicMock,
    email: str,
    password: str,
    message: str,
) -> None:
    """The user learns the reason and no email is sent."""
    page = _request_change(auth_client, email, password)

    assert message in page.text
    mock_send.assert_not_called()


def test_taken_address_is_only_revealed_to_its_owner(
    auth_client: FlaskClient,
    auth_user: User,
    make_user,
    mock_send: MagicMock,
) -> None:
    """Users cannot find out this way who else has an account."""
    make_user(email="Other@example.com", email_verified=True)

    page = _request_change(auth_client, "other@example.com")
    assert "sent a link" in page.text

    page = _submit(auth_client, _link(mock_send))
    assert "Another account uses this email address." in page.text
    assert auth_user.email == "testuser@example.com"


def test_expired_account_gives_the_address_back(
    auth_client: FlaskClient,
    auth_user: User,
    make_user,
    mock_send: MagicMock,
) -> None:
    """An account that was never verified does not keep it."""
    make_user(email="other@example.com")

    _request_change(auth_client, "other@example.com")
    _submit(auth_client, _link(mock_send))

    assert [u.email for u in User.query] == ["other@example.com"]


def test_link_is_useless_to_others(
    auth_client: FlaskClient,
    auth_user: User,
    make_user,
    mock_send: MagicMock,
    switch_user: Callable[[FlaskClient, User], None],
) -> None:
    """The link may have been sent to a stranger by mistake."""
    _request_change(auth_client, "new@example.com")
    path = _link(mock_send)
    switch_user(auth_client, make_user())

    page = auth_client.get(path, follow_redirects=True)

    assert "belongs to another account" in page.text
    assert auth_user.email == "testuser@example.com"


def test_requires_login(client: FlaskClient) -> None:
    """Visitors are sent to the login page, and back afterwards."""
    for path in (_URL, f"{_URL}/token"):
        response = client.get(path)
        assert response.status_code == 302
        assert "/login" in response.headers["Location"]


def test_requires_csrf_token(
    auth_client: FlaskClient, auth_user: User, mock_send: MagicMock
) -> None:
    """Neither form can be submitted by another website."""
    auth_client.post(
        _URL, data={"email": "new@example.com", "password": "testpass"}
    )
    mock_send.assert_not_called()

    _request_change(auth_client, "new@example.com")
    auth_client.post(_link(mock_send))
    assert auth_user.email == "testuser@example.com"


def test_requests_are_limited(
    auth_client: FlaskClient, mock_send: MagicMock
) -> None:
    """One user cannot use up the emails that everybody shares."""
    for i in range(MAX_REQUESTS_PER_USER + 3):
        g.pop("_login_user", None)
        page = _request_change(auth_client, f"new{i}@example.com")

    assert "Too many emails were requested." in page.text
    assert mock_send.call_count == MAX_REQUESTS_PER_USER


def test_failed_email(
    auth_client: FlaskClient,
    mock_send: MagicMock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The user knows not to wait for it, and the operator knows why."""
    mock_send.side_effect = RuntimeError("MailTrap is down")

    page = _request_change(auth_client, "new@example.com")

    assert "Failed to send the email." in page.text
    assert "MailTrap is down" in caplog.text
