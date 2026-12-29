"""Tests for the health route and the script that Docker checks it with."""

from __future__ import annotations

import socket
import threading
from collections.abc import Iterator
from unittest.mock import patch

import pytest
from werkzeug.serving import make_server

from scripts import healthcheck
from src import app as src_app
from src.helpers.trusted_hosts import get_trusted_hosts
from src.models import db


@pytest.fixture()
def port() -> Iterator[int]:
    """Serve the real application and return its port."""
    server = make_server("127.0.0.1", 0, src_app)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    yield server.server_port
    server.shutdown()
    thread.join()
    server.server_close()


def test_route_does_not_use_the_database() -> None:
    """The check stays cheap, and does not fail because of a busy database."""
    # Runs before any request once in a while, and is not part of the route.
    with (
        patch("src.helpers.profile_expiry._is_due", return_value=False),
        src_app.app_context(),
        patch.object(db.engine, "connect", side_effect=AssertionError),
    ):
        response = src_app.test_client().get(
            "/health", base_url="http://localhost"
        )

    assert (response.status_code, response.text) == (200, "ok\n")
    assert response.headers["Cache-Control"] == "no-store"
    assert "Set-Cookie" not in response.headers


@pytest.mark.parametrize(
    "hosts",
    ["", "localhost", "site.example, www.site.example", " , .site.example:443"],
)
def test_passes_for_any_trusted_hosts(
    hosts: str, port: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The check asks for a host that the site answers to."""
    monkeypatch.setenv("TRUSTED_HOSTS", hosts)
    monkeypatch.setitem(src_app.config, "TRUSTED_HOSTS", get_trusted_hosts())

    healthcheck.check(port=port)


def test_international_host_name(monkeypatch: pytest.MonkeyPatch) -> None:
    """Headers cannot contain such a name as it is."""
    monkeypatch.setenv("TRUSTED_HOSTS", "bücher.example")

    assert healthcheck.get_host() == "xn--bcher-kva.example"


def test_fails_if_the_site_answers_with_an_error(
    port: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An answer alone does not count as healthy."""
    monkeypatch.setitem(src_app.config, "TRUSTED_HOSTS", ["other.example"])
    monkeypatch.setenv("TRUSTED_HOSTS", "site.example")

    with pytest.raises(SystemExit, match="status 400"):
        healthcheck.check(port=port)


def test_fails_if_the_site_hangs(monkeypatch: pytest.MonkeyPatch) -> None:
    """Connections are accepted, but never answered."""
    monkeypatch.setattr(healthcheck, "TIMEOUT", 0.1)
    with socket.create_server(("127.0.0.1", 0)) as server:
        with pytest.raises(SystemExit, match="No answer"):
            healthcheck.check(port=server.getsockname()[1])


def test_fails_if_nothing_listens() -> None:
    """The site has not started or has crashed."""
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        with pytest.raises(SystemExit, match="No answer"):
            healthcheck.check(port=unused.getsockname()[1])
