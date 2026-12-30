"""Check that the server only installs the packages it needs."""

from pathlib import Path

ROOT = Path(__file__).parent.parent


def requirement_lines(name: str) -> list[str]:
    """Return the lines of a requirements file, without comments."""
    lines = (ROOT / name).read_text(encoding="utf-8").splitlines()
    return [line for line in lines if line and not line.startswith("#")]


def package_names(name: str) -> set[str]:
    """Return the lowercase names of the packages that a file pins."""
    lines = requirement_lines(name)
    return {line.split("==")[0].lower() for line in lines if "==" in line}


def test_development_tools_are_not_installed_on_the_server() -> None:
    """The Dockerfile and the deployment install requirements.txt."""
    tools = {
        "basedpyright",
        "nodejs-wheel-binaries",
        "pylint",
        "pytest",
        "ruff",
    }

    assert tools <= package_names("requirements-dev.txt")
    assert not tools & package_names("requirements.txt")


def test_development_includes_the_runtime_packages() -> None:
    """One command installs everything, and each package has a single pin."""
    assert "-r requirements.txt" in requirement_lines("requirements-dev.txt")
    assert not (
        package_names("requirements.txt")
        & package_names("requirements-dev.txt")
    )
