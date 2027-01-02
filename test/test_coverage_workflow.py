"""Tests for the coverage report that the Pytest workflow uploads."""

from pathlib import Path

ROOT = Path(__file__).parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "pytest.yml"


def test_uploads_the_report_that_pytest_writes() -> None:
    """The tests write an LCOV file, and the upload step reads it."""
    text = WORKFLOW.read_text(encoding="utf-8")

    assert "--cov --cov-report=term --cov-report=lcov\n" in text
    assert "uses: coverallsapp/github-action@v2\n" in text
    assert "file: coverage.lcov\n" in text


def test_upload_failure_does_not_stop_a_deploy() -> None:
    """The Deploy workflow runs these tests before it updates the server."""
    text = WORKFLOW.read_text(encoding="utf-8")

    assert "fail-on-error: false\n" in text


def test_readme_shows_the_coverage_badge() -> None:
    """The badge shows the coverage of the main branch."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")

    assert (
        "https://coveralls.io/repos/github/bmoneill/overachiever/"
        "badge.svg?branch=main"
    ) in readme
