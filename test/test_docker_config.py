"""Tests for the files that build the Docker image and run it."""

import re
from pathlib import Path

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
