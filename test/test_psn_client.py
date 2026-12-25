"""Tests for :mod:`src.api.psn_client`.

The real PSNAWP library runs against a fake HTTP adapter.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Generator
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
import requests
from flask import Flask
from flask_login import login_user
from psn_fakes import ACCOUNT_ID, FakePSN

from src.api import psn_client as module
from src.api.psn_client import PSNBudgetError, PSNClient, PSNError
from src.helpers import rate_limit


@pytest.fixture(autouse=True)
def _frozen_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Count all requests of a test in the same window."""
    monkeypatch.setattr(rate_limit, "time", SimpleNamespace(time=lambda: 0))


@pytest.fixture()
def server(db_session) -> Generator[FakePSN]:
    """Route every PSNAWP request to a :class:`FakePSN`."""
    fake = FakePSN(lambda path, query: (200, {"onlineId": "Tester"}))
    create = module._create_psnawp

    def create_with_fake(npsso: str):
        """Create the usual client, then swap its transport."""
        psnawp = create(npsso)
        psnawp.authenticator.request_builder.session.mount("https://", fake)
        return psnawp

    with (
        patch.object(module, "PSN_NPSSO", "token"),
        patch.object(module, "_create_psnawp", create_with_fake),
    ):
        yield fake


def _lookup(psnawp) -> str:
    """Make one PSN request."""
    return psnawp.user(account_id=ACCOUNT_ID).online_id


def test_missing_token_raises() -> None:
    """Without a token, no request should be attempted."""
    func = MagicMock()
    with pytest.raises(PSNError, match="PSN_NPSSO is not set"):
        PSNClient().call(("a",), func)
    func.assert_not_called()


def test_results_are_cached(server: FakePSN) -> None:
    """Repeating a call should not send another request."""
    client = PSNClient()
    assert client.call(("a",), _lookup) == "Tester"
    assert client.call(("a",), _lookup) == "Tester"
    assert len(server.calls) == 1


def test_cache_expires_and_is_pruned(server: FakePSN) -> None:
    """Old entries should be fetched again and removed from memory."""
    client = PSNClient()
    client.call(("a",), _lookup)
    client.call(("b",), _lookup)
    client._cache = {k: (0.0, v[1]) for k, v in client._cache.items()}

    client.call(("a",), _lookup)

    assert len(server.calls) == 3
    assert list(client._cache) == [("a",)]


def test_exhausted_allowance_fails_without_sleeping(server: FakePSN) -> None:
    """Hitting the request cap should raise at once, not block a worker."""
    with patch.object(module, "MAX_REQUESTS_PER_WINDOW", 3):
        client = PSNClient()
        client.call(("a",), _lookup)  # Two login requests and one lookup.
        started = time.monotonic()
        with pytest.raises(PSNError, match="Too many PSN requests"):
            client.call(("b",), _lookup)
    assert time.monotonic() - started < 1
    assert len(server.calls) == 1


def test_private_profile_only_affects_that_user(server: FakePSN) -> None:
    """A 403 should be remembered for its key without pausing others."""
    client = PSNClient()
    server.handler = lambda path, query: (403, {})
    for _ in range(2):
        with pytest.raises(PSNError, match="private"):
            client.call(("private",), _lookup)
    assert len(server.calls) == 1

    server.handler = lambda path, query: (200, {"onlineId": "Other"})
    assert client.call(("public",), _lookup) == "Other"


@pytest.mark.parametrize(
    ("status", "message"), [(429, "rate limit"), (401, "login failed")]
)
def test_account_level_errors_pause_requests(
    server: FakePSN, status: int, message: str
) -> None:
    """Rate-limit and login errors should pause every uncached call."""
    client = PSNClient()
    client.call(("cached",), _lookup)
    server.handler = lambda path, query: (status, {})
    with pytest.raises(PSNError, match=message):
        client.call(("a",), _lookup)
    sent = len(server.calls)

    with pytest.raises(PSNError, match="paused"):
        client.call(("b",), _lookup)
    assert len(server.calls) == sent
    assert client.call(("cached",), _lookup) == "Tester"


def test_requests_resume_after_pause(server: FakePSN) -> None:
    """Once the pause ends, requests should be sent again."""
    client = PSNClient()
    client._paused_until = time.time() - 1
    assert client.call(("a",), _lookup) == "Tester"


def test_expired_token_pauses(server: FakePSN) -> None:
    """A rejected NPSSO token should be reported and not retried."""
    server.login_ok = False
    client = PSNClient()
    with pytest.raises(PSNError, match="may have expired"):
        client.call(("a",), _lookup)
    with pytest.raises(PSNError, match="paused"):
        client.call(("a",), _lookup)
    assert server.logins == 1


def test_bad_request_logs_in_again(server: FakePSN) -> None:
    """A 400 may mean a dead refresh token, so the next call logs in."""
    client = PSNClient()

    def bad_request(psnawp) -> None:
        """Send a request that PSN rejects."""
        psnawp.authenticator.get(url="https://example.test/bad")

    server.handler = lambda path, query: (400, {})
    with pytest.raises(PSNError, match="Failed to fetch"):
        client.call(("a",), bad_request)

    server.handler = lambda path, query: (200, {"onlineId": "Tester"})
    client.call(("b",), _lookup)
    assert server.logins == 2


@pytest.mark.parametrize(
    "error", [requests.exceptions.Timeout("secret"), KeyError("secret")]
)
def test_unexpected_errors_are_hidden(
    server: FakePSN, error: Exception
) -> None:
    """Network and parsing errors should become a generic message."""
    with pytest.raises(PSNError) as caught:
        PSNClient().call(("a",), MagicMock(side_effect=error))
    assert str(caught.value) == "Failed to fetch data from PSN."


def test_busy_client_raises(server: FakePSN) -> None:
    """A caller should give up if another request holds the lock."""
    client = PSNClient()
    with patch.object(module, "LOCK_TIMEOUT", 0.01), client._lock:
        with pytest.raises(PSNError, match="busy"):
            client.call(("a",), _lookup)


def test_client_works_across_threads(server: FakePSN, app: Flask) -> None:
    """gunicorn threads share one client, including its SQLite limiter."""
    client = PSNClient()
    results: list[str] = []

    def handle_request(number: int) -> None:
        """Do what a worker thread does for one page view."""
        with app.app_context():
            results.append(client.call((number,), _lookup))

    threads = [
        threading.Thread(target=handle_request, args=(i,)) for i in range(4)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results == ["Tester"] * 4
    assert server.logins == 1


def test_default_timeout_is_applied() -> None:
    """Requests without a timeout should be given one."""
    with patch("requests.adapters.HTTPAdapter.send") as send:
        module._TimeoutAdapter().send(MagicMock(), timeout=None)
    assert send.call_args.kwargs["timeout"] == module.REQUEST_TIMEOUT


def test_real_client_uses_timeout_adapter() -> None:
    """The adapter should be installed on PSNAWP's session."""
    session = module._create_psnawp(
        "token"
    ).authenticator.request_builder.session
    adapter = session.get_adapter("https://m.np.playstation.com")
    assert isinstance(adapter, module._TimeoutAdapter)


def test_fresh_result_replaces_the_cached_one(server: FakePSN) -> None:
    """A fresh call sends a request, and later calls use its result."""
    client = PSNClient()
    client.call(("a",), _lookup)
    server.handler = lambda path, query: (200, {"onlineId": "Renamed"})

    assert client.call(("a",), _lookup) == "Tester"
    assert client.call(("a",), _lookup, fresh=True) == "Renamed"
    assert client.call(("a",), _lookup) == "Renamed"
    assert len(server.calls) == 2


def _call_until_refused(client: PSNClient, name: str) -> int:
    """Make different calls until one is refused, and return their number."""
    for number in range(module.MAX_REQUESTS_PER_WINDOW + 1):
        try:
            client.call((name, number), _lookup)
        except PSNBudgetError:
            return number
    raise AssertionError("The allowance was never used up.")


def test_visitors_have_an_allowance_each(
    server: FakePSN, route_app: Flask, make_user, db_session
) -> None:
    """Regression test: one visitor could use up the requests of everyone."""
    user = make_user()
    db_session.commit()
    client = PSNClient()

    with route_app.test_request_context("/"):
        _call_until_refused(client, "anonymous")
        # Refused requests must not use up the allowance of the process.
        for _ in range(module.MAX_REQUESTS_PER_WINDOW):
            with pytest.raises(PSNBudgetError, match="Too many requests"):
                client.call(("refused",), _lookup)
        # Known answers are still available.
        assert client.call(("anonymous", 0), _lookup) == "Tester"

    share = module.MAX_VISITOR_REQUESTS_PER_WINDOW
    assert len(server.calls) == share - 2  # Two requests were for the login.

    with route_app.test_request_context("/"):
        login_user(user)
        # The refusal is not remembered for others.
        assert client.call(("refused",), _lookup) == "Tester"
        assert _call_until_refused(client, "user") == share - 1


def test_one_visitor_cannot_use_up_a_process() -> None:
    """Counters are reset at fixed times, so a visitor can use two shares."""
    share = module.MAX_VISITOR_REQUESTS_PER_WINDOW
    assert 0 < 2 * share < module.MAX_REQUESTS_PER_WINDOW


def test_processes_share_a_limit(server: FakePSN) -> None:
    """All processes together stay below what PSN allows."""
    with (
        patch.object(module, "MAX_SHARED_REQUESTS_PER_WINDOW", 7),
        patch.object(module, "MAX_VISITOR_REQUESTS_PER_WINDOW", 100),
    ):
        calls = [_call_until_refused(PSNClient(), "a") for _ in range(2)]

    # Each one has to log in, which takes two requests.
    assert calls == [5, 0]
