"""Tests for :mod:`src.helpers.background`."""

from __future__ import annotations

import threading

import pytest
from flask import Flask, request

from src.helpers.background import run_in_background


def test_runs_in_another_thread_with_the_request() -> None:
    """The caller does not wait, and addresses of pages can be built."""
    app = Flask(__name__)
    seen: list[object] = []
    may_run, done = threading.Event(), threading.Event()

    def task(value: str) -> None:
        """Record how it was called once the caller has continued."""
        may_run.wait(5)
        seen.extend([value, request.path, threading.current_thread()])
        done.set()

    with app.test_request_context("/page"):
        run_in_background(task, "a")
        assert not seen
        may_run.set()

    assert done.wait(5)
    assert seen[:2] == ["a", "/page"]
    assert seen[2] is not threading.current_thread()


def test_errors_are_logged(caplog: pytest.LogCaptureFixture) -> None:
    """Nobody else would notice them."""
    app = Flask(__name__)

    def task() -> None:
        """Fail."""
        raise RuntimeError("MailTrap is down")

    before = set(threading.enumerate())
    with app.test_request_context():
        run_in_background(task)
        for thread in set(threading.enumerate()) - before:
            thread.join(5)

    assert "MailTrap is down" in caplog.text
