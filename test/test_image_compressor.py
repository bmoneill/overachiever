"""Tests for ``scripts/image_compressor.py``."""

from __future__ import annotations

import os
import time
from pathlib import Path
from unittest.mock import patch

import pytest
from PIL import Image

from scripts.image_compressor import compress_image, remove_abandoned_files

CLEAR = (255, 0, 0, 0)
SOLID = (255, 0, 0, 255)


def _save(path: Path, mode: str, size: tuple[int, int], color=None) -> None:
    """Write an image like those that platforms offer, without an extension."""
    Image.new(mode, size, color or "red").save(path, "PNG")


@pytest.fixture()
def path(tmp_path: Path) -> Path:
    """Path of a cached image, in a directory of its own."""
    return tmp_path / "abc123"


@pytest.mark.parametrize(
    ("size", "expected"),
    [
        ((460, 215), (273, 128)),
        ((256, 256), (128, 128)),
        ((64, 64), (64, 64)),
        ((200, 100), (200, 100)),
        ((1, 1000), (1, 128)),
    ],
)
def test_only_large_images_are_resized(
    path: Path, size: tuple[int, int], expected: tuple[int, int]
) -> None:
    """Regression test: small icons were scaled up."""
    _save(path, "RGB", size)

    compress_image(str(path))

    with Image.open(path) as img:
        assert (img.format, img.size) == ("JPEG", expected)


@pytest.mark.parametrize("height", [64, 256])
def test_transparency_is_kept(path: Path, height: int) -> None:
    """Regression test: transparent parts became black."""
    img = Image.new("RGBA", (height, height), CLEAR)
    img.paste(SOLID, (0, 0, height // 2, height))
    img.save(path, "PNG")

    compress_image(str(path))

    with Image.open(path) as img:
        assert img.format == "PNG"
        assert img.height == min(height, 128)
        assert img.convert("RGBA").getpixel((2, 2)) == SOLID
        assert img.convert("RGBA").getpixel((img.width - 2, 2))[3] == 0


@pytest.mark.parametrize("mode", ["RGBA", "LA", "P", "L", "1", "CMYK"])
def test_opaque_images_become_jpegs(path: Path, mode: str) -> None:
    """An alpha channel alone does not make an image transparent."""
    img = Image.new("RGBA", (32, 32), SOLID).convert(mode)
    img.save(path, "TIFF" if mode == "CMYK" else "PNG")

    compress_image(str(path))

    with Image.open(path) as img:
        assert (img.format, img.mode) == ("JPEG", "RGB")


def test_permissions_are_kept(path: Path) -> None:
    """Another web server may be the one that reads the file."""
    _save(path, "RGB", (256, 256))
    path.chmod(0o640)

    compress_image(str(path))

    assert path.stat().st_mode & 0o777 == 0o640


def test_old_version_is_served_until_the_new_one_is_complete(
    path: Path,
) -> None:
    """Regression test: requests could receive half an image."""
    _save(path, "RGB", (256, 256))
    before = path.read_bytes()
    replace, seen = os.replace, []

    def check(source: str, target: str) -> None:
        """Look at both files right before one replaces the other."""
        with Image.open(source) as img:
            img.load()
        seen.append(path.read_bytes())
        replace(source, target)

    with patch("scripts.image_compressor.os.replace", check):
        compress_image(str(path))

    assert seen == [before]
    assert path.read_bytes() != before
    assert list(path.parent.iterdir()) == [path]


def test_failure_keeps_the_image(path: Path) -> None:
    """Nothing is left behind, and the image still works."""
    _save(path, "RGB", (256, 256))
    before = path.read_bytes()

    def fail(_self: Image.Image, target: str, *_args, **_kwargs) -> None:
        """Run out of space after a few bytes."""
        Path(target).write_bytes(b"half")
        raise OSError("No space left on device")

    with patch.object(Image.Image, "save", fail), pytest.raises(OSError):
        compress_image(str(path))

    assert path.read_bytes() == before
    assert list(path.parent.iterdir()) == [path]


@pytest.mark.parametrize("newer", [None, b"new avatar"])
def test_image_changed_meanwhile(path: Path, newer: bytes | None) -> None:
    """A deleted avatar does not come back, nor does an outdated one."""
    _save(path, "RGB", (256, 256))
    save = Image.Image.save

    def interfere(img: Image.Image, *args, **kwargs) -> None:
        """Let the site change the file while the new version is written."""
        save(img, *args, **kwargs)
        path.unlink()
        if newer:
            path.write_bytes(newer)

    with patch.object(Image.Image, "save", interfere):
        compress_image(str(path))

    remaining = {p.name: p.read_bytes() for p in path.parent.iterdir()}
    assert remaining == ({path.name: newer} if newer else {})


def test_abandoned_files_are_removed(path: Path) -> None:
    """Only what a killed compressor left, not what is still written."""
    old = path.with_name("a.0123.compressing")
    recent = path.with_name("b.0123.compressing")
    for file in (path, old, recent):
        file.write_bytes(b"")
    two_hours_ago = time.time() - 2 * 60 * 60
    for file in (path, old):
        os.utime(file, (two_hours_ago, two_hours_ago))

    remove_abandoned_files(str(path.parent))
    remove_abandoned_files(str(path.parent / "missing"))

    assert set(path.parent.iterdir()) == {path, recent}
