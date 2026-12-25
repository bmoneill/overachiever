"""Tests for :mod:`src.helpers.cross_site` and its use by the app."""

from __future__ import annotations

import pytest
from flask import Request
from werkzeug.test import EnvironBuilder

from src import app as src_app
from src.helpers.cross_site import is_cross_site

SITE = "https://overachiever.io"


def _request(headers: dict[str, str]) -> Request:
    """Return a request to our site with the given headers."""
    return Request(
        EnvironBuilder(
            "/", method="POST", base_url=SITE, headers=headers
        ).get_environ()
    )


class TestIsCrossSite:
    """Tests for :func:`is_cross_site`."""

    @pytest.mark.parametrize(
        "headers",
        [
            {"Sec-Fetch-Site": "same-origin"},
            {"Sec-Fetch-Site": "none"},
            {"Sec-Fetch-Site": "same-origin", "Origin": "null"},
            {"Origin": SITE},
            {"Origin": "http://overachiever.io"},
            {"Origin": "https://OverAchiever.io"},
            {},
        ],
    )
    def test_own_requests(self, headers: dict[str, str]) -> None:
        """Our own pages, and programs other than browsers, are allowed."""
        assert not is_cross_site(_request(headers))

    @pytest.mark.parametrize(
        "headers",
        [
            {"Sec-Fetch-Site": "cross-site"},
            {"Sec-Fetch-Site": "same-site"},
            {"Sec-Fetch-Site": "cross-site", "Origin": SITE},
            {"Origin": "https://evil.example"},
            {"Origin": "https://overachiever.io.evil.example"},
            {"Origin": "https://overachiever.io:8443"},
            {"Origin": "https://blog.overachiever.io"},
            {"Origin": "null"},
            {"Origin": ""},
            {"Origin": "http://["},
        ],
    )
    def test_requests_of_other_sites(self, headers: dict[str, str]) -> None:
        """Other websites are recognised, including our own subdomains."""
        assert is_cross_site(_request(headers))


def _changing_routes() -> list[tuple[str, str]]:
    """Return the method and an example path of every route with side effects."""
    routes = []
    adapter = src_app.url_map.bind("localhost")
    for rule in src_app.url_map.iter_rules():
        for method in rule.methods - {"GET", "HEAD", "OPTIONS"}:
            path = adapter.build(
                rule.endpoint, dict.fromkeys(rule.arguments, "1"), method
            )
            routes.append((method, path))
    return sorted(routes)


class TestApplicationIsProtected:
    """Regression tests: other websites could submit all of our forms."""

    def test_there_are_routes_to_check(self) -> None:
        """Make sure that the test below does not pass for lack of routes."""
        assert ("POST", "/settings/psn/unlink") in _changing_routes()
        assert len(_changing_routes()) >= 15

    @pytest.mark.parametrize(("method", "path"), _changing_routes())
    @pytest.mark.parametrize(
        "headers",
        [{"Sec-Fetch-Site": "cross-site"}, {"Origin": "https://evil.example"}],
    )
    def test_cross_site_request_is_rejected(
        self, method: str, path: str, headers: dict[str, str]
    ) -> None:
        """No route with side effects can be used by another website."""
        response = src_app.test_client().open(
            path, method=method, headers=headers
        )
        assert response.status_code == 403

    def test_own_request_is_handled(self) -> None:
        """Our own forms still work."""
        response = src_app.test_client().post(
            "/resend-verification",
            headers={
                "Sec-Fetch-Site": "same-origin",
                "Origin": "http://localhost",
            },
        )
        assert response.status_code == 302

    def test_links_from_other_sites_work(self) -> None:
        """Following a link does not change anything, so it is allowed."""
        response = src_app.test_client().get(
            "/login", headers={"Sec-Fetch-Site": "cross-site"}
        )
        assert response.status_code == 200
