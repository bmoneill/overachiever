"""Stand-ins for responses of the platform APIs."""

from __future__ import annotations

import json

import requests


def make_response(
    status_code: int = 200, json_data: object = None
) -> requests.Response:
    """Build a real response, which unlike a mock can be cached."""
    response = requests.Response()
    response.status_code = status_code
    response._content = json.dumps(
        {} if json_data is None else json_data
    ).encode()
    return response
