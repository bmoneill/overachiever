"""Runs scripts of the website in Node.js, on a stand-in for their page."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from nodejs_wheel import node

_TEST_DIR = Path(__file__).parent
_SCRIPT_DIR = _TEST_DIR.parent / "src" / "static" / "js"


def run_scripts(page: str, steps: list[list], *scripts: str) -> dict[str, Any]:
    """
    Return the requests that ``steps`` lead to, and what the page shows then.

    :param page: The file name of the stand-in, which is in this directory.
    :param steps: What happens on the page, see the stand-in.
    :param scripts: The file names of the scripts, in loading order.
    """
    result = node(
        [
            str(_TEST_DIR / page),
            json.dumps(steps),
            *(str(_SCRIPT_DIR / script) for script in scripts),
        ],
        return_completed_process=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)
