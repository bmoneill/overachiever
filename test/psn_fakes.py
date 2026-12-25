"""Fake PSN server used to run the real PSNAWP library without a network."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from requests import PreparedRequest, Response
from requests.adapters import BaseAdapter

from src.api import psn, psn_client

ACCOUNT_ID = "1234567890123456789"
TITLE_ID = "NPWR10600_00"

Handler = Callable[[str, dict[str, list[str]]], tuple[int, Any]]


class FakePSN(BaseAdapter):
    """HTTP adapter that answers logins and delegates everything else.

    Attributes:
        handler: Returns ``(status, body)`` for a path and its query.
        calls: ``(path, query)`` for each non-login request.
        logins: Number of logins made with the NPSSO token.
        login_ok: Whether the NPSSO token is accepted.
    """

    def __init__(self, handler: Handler) -> None:
        super().__init__()
        self.handler = handler
        self.calls: list[tuple[str, dict[str, list[str]]]] = []
        self.logins = 0
        self.login_ok = True

    def send(self, request: PreparedRequest, **_: Any) -> Response:
        """Answer *request* without using the network."""
        url = urlparse(request.url or "")
        response = Response()
        response.request = request
        response.url = request.url or ""
        response.status_code = 200
        body: Any = {}

        if url.path.endswith("/oauth/authorize"):
            self.logins += 1
            response.status_code = 302
            response.headers["location"] = (
                "app://redirect?code=abc"
                if self.login_ok
                else "app://redirect?error=login_required&error_code=4165"
            )
        elif url.path.endswith("/oauth/token"):
            body = {
                "access_token": "access",
                "refresh_token": "refresh",
                "expires_in": 3600,
                "refresh_token_expires_in": 5000000,
            }
        else:
            query = parse_qs(url.query)
            self.calls.append((url.path, query))
            response.status_code, body = self.handler(url.path, query)

        response._content = json.dumps(body).encode()
        return response

    def close(self) -> None:
        """Nothing to clean up."""


@contextmanager
def connected_psn(fake: FakePSN) -> Iterator[None]:
    """Let the application use a new client that is connected to *fake*."""
    create = psn_client._create_psnawp

    def create_with_fake(npsso: str) -> Any:
        """Create the usual client, then swap its transport."""
        psnawp = create(npsso)
        psnawp.authenticator.request_builder.session.mount("https://", fake)
        return psnawp

    with (
        patch.object(psn_client, "PSN_NPSSO", "token"),
        patch.object(psn_client, "_create_psnawp", create_with_fake),
        patch.object(psn, "psn_client", psn_client.PSNClient()),
    ):
        yield
