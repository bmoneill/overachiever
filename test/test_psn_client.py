"""Tests for :mod:`src.api.psn_client`.

The real PSNAWP library runs against a fake HTTP adapter.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Generator
from unittest.mock import MagicMock, patch

import pytest
from psn_fakes import ACCOUNT_ID, FakePSN
import requests

from src.api import psn_client as module
from src.api.psn_client import PSNClient, PSNError


@pytest.fixture()
def server() -> Generator[FakePSN]:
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


def test_client_works_across_threads(server: FakePSN) -> None:
    """gunicorn threads share one client, including its SQLite limiter."""
    client = PSNClient()
    results: list[str] = []
    threads = [
        threading.Thread(
            target=lambda i=i: results.append(client.call((i,), _lookup))
        )
        for i in range(4)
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
