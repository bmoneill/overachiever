"""Configuration of the application from environment variables."""

from __future__ import annotations

import os

from flask import Flask

from .helpers.client_address import get_trusted_proxy_count
from .helpers.trusted_hosts import get_trusted_hosts

# The value in .env.example, which is public and must not be used.
PLACEHOLDER_SECRET_KEY: str = "your_secret_key_here"


def env_flag(name: str, default: bool) -> bool:
    """
    Return whether the environment variable ``name`` turns something on.

    :param name: Name of the environment variable.
    :param default: The result if the variable is missing or empty.
    """
    value = os.environ.get(name, "").strip().lower()
    if not value:
        return default
    return value in ("1", "true", "yes", "on")


def get_secret_key() -> str:
    """
    Return the key that protects sessions from being forged.

    There is no fallback: every worker process would make up a key of its own,
    and could not read the sessions created by the others.

    :raises RuntimeError: If no key, or only the placeholder, is configured.
    """
    key = os.environ.get("SECRET_KEY", "").strip()
    if not key or key == PLACEHOLDER_SECRET_KEY:
        raise RuntimeError(
            "SECRET_KEY is not set. Generate one with "
            "`python3 -c 'import secrets; print(secrets.token_hex())'` and "
            "add it to your .env file."
        )
    return key


def configure(app: Flask) -> None:
    """Apply the configuration to the Flask application."""
    app.secret_key = get_secret_key()
    app.config["TRUSTED_HOSTS"] = get_trusted_hosts()
    app.config["TRUSTED_PROXY_COUNT"] = get_trusted_proxy_count()
    # Browsers then do not send the session over plain HTTP.  See
    # helpers/csrf.py for the setting that keeps it from other websites.
    app.config["SESSION_COOKIE_SECURE"] = env_flag(
        "SESSION_COOKIE_SECURE", default=True
    )
