"""Tests for :mod:`src.routes.static` and :mod:`src.helpers.image_types`."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image

from src import app as src_app
from src.helpers.image_types import get_image_type


@pytest.fixture()
def image_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Serve static files from an empty directory, and return its images."""
    monkeypatch.setattr(src_app, "root_path", str(tmp_path))
    directory = tmp_path / "static" / "img"
    directory.mkdir(parents=True)
    return directory


def _image(image_format: str) -> bytes:
    """Return a small image."""
    data = io.BytesIO()
    Image.new("RGB", (4, 4)).save(data, image_format)
    return data.getvalue()


@pytest.mark.parametrize("image_format", ["JPEG", "PNG", "GIF", "WEBP"])
def test_cached_images_have_their_type(
    image_dir: Path, image_format: str
) -> None:
    """Browsers must not guess it, and the name does not tell."""
    (image_dir / "abc").write_bytes(_image(image_format))

    response = src_app.test_client().get("/static/img/abc")

    assert response.mimetype == Image.MIME[image_format]
    assert response.headers["Cache-Control"] == "max-age=1209600"


@pytest.mark.parametrize("content", [b"", b"<html></html>", b"RIFF1234WAVE"])
def test_other_files_have_no_image_type(
    image_dir: Path, content: bytes
) -> None:
    """Something else than an image is not presented as one."""
    (image_dir / "abc").write_bytes(content)

    response = src_app.test_client().get("/static/img/abc")

    assert response.status_code == 200
    assert response.mimetype == "application/octet-stream"


def test_missing_file(tmp_path: Path) -> None:
    """The route answers with a 404 itself."""
    assert get_image_type(str(tmp_path / "missing")) is None
    assert get_image_type(None) is None


@pytest.mark.parametrize(
    "path", ["/static/img/missing", "/static/img/../../secret"]
)
def test_only_existing_static_files(
    image_dir: Path, tmp_path: Path, path: str
) -> None:
    """Files outside of the static directory are not served."""
    (tmp_path / "secret").write_text("secret")

    assert src_app.test_client().get(path).status_code == 404


def test_other_types_come_from_the_name() -> None:
    """Stylesheets and scripts would not work with a wrong type."""
    client = src_app.test_client()

    assert client.get("/static/css/tokens.css").mimetype == "text/css"
    assert client.get("/static/js/nav.js").mimetype == "text/javascript"
