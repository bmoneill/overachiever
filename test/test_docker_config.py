"""Tests for the files that build the Docker image and run it."""

import importlib
import re
from pathlib import Path

from flask import Flask

from scripts import healthcheck

ROOT = Path(__file__).parent.parent


def config_lines(name: str) -> list[str]:
    """Return the lines of a file in the repository, without comments."""
    lines = (ROOT / name).read_text(encoding="utf-8").splitlines()
    stripped = (line.strip() for line in lines)
    return [line for line in stripped if line and not line.startswith("#")]


def copied_paths() -> list[str]:
    """Return the paths that the Dockerfile copies into the image."""
    paths: list[str] = []
    for line in config_lines("Dockerfile"):
        instruction, *args = line.split()
        if instruction.upper() in ("COPY", "ADD"):
            # The last argument is the destination.
            paths += [arg for arg in args if not arg.startswith("--")][:-1]
    return paths


def compose_list(key: str) -> list[str]:
    """Return the items of the list called ``key`` in compose.yaml."""
    text = (ROOT / "compose.yaml").read_text(encoding="utf-8")
    block = re.search(rf"^ *{key}:\n((?: *(?:- |#).*\n)+)", text, re.MULTILINE)
    assert block, f"compose.yaml has no list called {key}"
    items = re.findall(r"^ *- (.*)$", block.group(1), re.MULTILINE)
    return [item.strip("\"'") for item in items]


def test_image_does_not_contain_env_file() -> None:
    """Anyone who gets hold of the image could read the secrets in it."""
    paths = copied_paths()

    assert "src/" in paths
    assert not [path for path in paths if Path(path).name.startswith(".env")]


def test_build_ignores_env_files() -> None:
    """Copying a whole folder does not add the secrets either."""
    patterns = config_lines(".dockerignore")

    assert {"**/.env", "**/.env.*"} <= set(patterns)
    assert not [p for p in patterns if p.startswith("!") and ".env" in p]


def test_build_ignores_data_of_the_checkout() -> None:
    """The image contains no accounts, downloaded covers or avatars."""
    patterns = config_lines(".dockerignore")

    assert {"**/*.db", "src/static/img", "**/__pycache__"} <= set(patterns)


def test_build_keeps_platform_icons() -> None:
    """Git may ignore the icons that the user adds, but the image needs them."""
    patterns = config_lines(".dockerignore")

    assert not [p for p in patterns if p.endswith((".svg", "/static", "src"))]


def test_container_gets_env_file_at_runtime() -> None:
    """The settings reach the application although the image lacks them."""
    assert compose_list("env_file") == [".env"]


def test_port_is_only_published_locally() -> None:
    """Other machines cannot get around the proxy that handles HTTPS."""
    ports = compose_list("ports")

    assert ports
    assert all(port.startswith("127.0.0.1:") for port in ports), ports


def test_gunicorn_trusts_the_proxy() -> None:
    """The proxy's requests come from the Docker network, not from loopback.

    See :func:`test_port_is_only_published_locally` for what makes this safe.
    """
    assert 'FORWARDED_ALLOW_IPS: "*"' in config_lines("compose.yaml")


def test_volumes_are_used_by_the_image() -> None:
    """Regression test: a folder was mounted where nothing reads it."""
    dockerfile = "\n".join(config_lines("Dockerfile"))
    targets = [volume.split(":")[1] for volume in compose_list("volumes")]

    assert targets
    for target in targets:
        assert f"mkdir -p {target} " in dockerfile


def test_flask_commands_find_the_application() -> None:
    """Regression test: FLASK_APP named a file that does not exist."""
    prefix = "ENV FLASK_APP="
    lines = config_lines("Dockerfile")
    (name,) = [
        line.removeprefix(prefix) for line in lines if line.startswith(prefix)
    ]

    assert isinstance(importlib.import_module(name).app, Flask)


def test_health_check_uses_the_port_of_the_site() -> None:
    """The image has a health check, which asks where gunicorn listens."""
    dockerfile = "\n".join(config_lines("Dockerfile"))

    assert 'CMD ["python", "-m", "scripts.healthcheck"]' in dockerfile
    assert f"EXPOSE {healthcheck.PORT}" in dockerfile


def test_sample_settings_are_not_mistaken_for_real_ones() -> None:
    """Regression test: emails were sent from the address "sender email"."""
    settings = dict(line.split("=", 1) for line in config_lines(".env.example"))

    # The site refuses to start with this one, see src/config.py.
    del settings["SECRET_KEY"]
    assert settings["MAILTRAP_SENDER_EMAIL"] == ""
    assert settings["MAILTRAP_INBOX_ID"] == ""
    assert not [value for value in settings.values() if "your" in value]
