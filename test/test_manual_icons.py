"""Tests for :mod:`src.helpers.manual_icons` and ``scripts.import_icon``."""

import io
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image

from scripts import import_icon
from src.api.achievement_api import AchievementData
from src.api.library import LibraryEntry, save_library
from src.api.sync import _sync_achievements
from src.helpers import manual_icons
from src.helpers.manual_icons import (
    IconImportError,
    import_achievement_icon,
    import_game_icon,
    is_manual_icon,
    read_source,
)
from src.helpers.platform import PLATFORM_PSN, PLATFORM_STEAM, PLATFORM_XBOX


def _png() -> bytes:
    """Return a small valid image."""
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(buffer, "PNG")
    return buffer.getvalue()


@pytest.fixture(autouse=True)
def cache_dir(tmp_path):
    """Keep imported images out of the real cache."""
    directory = tmp_path / "img"
    with patch.object(manual_icons, "IMAGE_CACHE_DIR", str(directory)):
        yield directory


@pytest.fixture()
def source(tmp_path) -> str:
    """Return the path of a local image."""
    path = tmp_path / "icon.png"
    path.write_bytes(_png())
    return str(path)


def test_read_source_rejects_non_images(tmp_path):
    """Error pages and other files are not stored as icons."""
    path = tmp_path / "page.html"
    path.write_text("<html>Not found</html>")
    with pytest.raises(IconImportError, match="not a valid image"):
        read_source(str(path))


def test_read_source_reports_missing_file(tmp_path):
    """A file that does not exist is reported."""
    with pytest.raises(IconImportError, match="Could not read"):
        read_source(str(tmp_path / "missing.png"))


def test_read_source_rejects_large_images(source):
    """Oversized images are refused."""
    with patch.object(manual_icons, "MAX_IMAGE_BYTES", 10):
        with pytest.raises(IconImportError, match="larger"):
            read_source(source)


@patch("src.helpers.manual_icons.requests.get")
def test_read_source_downloads_urls(mock_get):
    """HTTP addresses are downloaded."""
    response = MagicMock()
    response.iter_content.return_value = [_png()]
    mock_get.return_value.__enter__.return_value = response
    assert read_source("https://example.com/a.png") == _png()


def test_game_icon_is_stored(db_session, make_title, source, cache_dir):
    """The file is stored under a name that marks it as imported."""
    title = make_title(image_url="https://example.com/broken.jpg")

    url = import_game_icon(title.id, source)

    assert title.image_url == url
    assert is_manual_icon(url)
    assert (cache_dir / url.rsplit("/", 1)[1]).read_bytes() == _png()


@pytest.mark.parametrize("platform", [PLATFORM_PSN, PLATFORM_STEAM])
def test_game_sync_keeps_import(
    db_session, make_user, make_title, source, platform
):
    """A library sync does not replace an imported game icon."""
    title = make_title(platform=platform, platform_title_id="10")
    url = import_game_icon(title.id, source)

    save_library(
        make_user().id,
        platform,
        [LibraryEntry(platform_title_id="10", image_path="/static/img/new")],
    )

    assert title.image_url == url


@pytest.mark.parametrize(
    "platform, is_x360",
    [
        (PLATFORM_PSN, False),
        (PLATFORM_STEAM, False),
        (PLATFORM_XBOX, False),
        (PLATFORM_XBOX, True),
    ],
)
def test_achievement_sync_keeps_import(
    db_session,
    make_user,
    make_title,
    make_achievement,
    source,
    platform,
    is_x360,
):
    """A sync does not replace an imported achievement icon."""
    title = make_title(platform=platform, platform_title_id="100")
    achievement = make_achievement(
        title_id=title.id, achievement_id="7", image_url=None
    )
    url = import_achievement_icon(title.id, "7", source)
    synced = AchievementData(
        achievement_id="7",
        achievement_name="First Blood",
        image_url="/static/img/from-platform",
    )

    _sync_achievements(title, [synced], make_user().id, is_x360)
    db_session.commit()

    assert achievement.image_url == url


def test_compressor_is_applied(db_session, make_title, source, cache_dir):
    """The given compressor changes the stored file."""

    def compress(path: str) -> None:
        with open(path, "wb") as file:
            file.write(b"small")

    title = make_title(image_url=None)
    url = import_game_icon(title.id, source, compress)
    assert (cache_dir / url.rsplit("/", 1)[1]).read_bytes() == b"small"
    assert len(list(cache_dir.iterdir())) == 1


def test_unknown_game(db_session, source):
    """An unknown game ID is reported."""
    with pytest.raises(IconImportError, match="no game"):
        import_game_icon(999, source)


@pytest.mark.parametrize("key", ["7", "First Blood"])
def test_achievement_by_id_or_name(
    db_session, make_title, make_achievement, source, key
):
    """Achievements are found by platform ID or exact name."""
    title = make_title()
    achievement = make_achievement(
        title_id=title.id,
        achievement_id="7",
        achievement_name="First Blood",
        image_url=None,
    )
    url = import_achievement_icon(title.id, key, source)
    assert achievement.image_url == url


def test_unknown_achievement_lists_choices(
    db_session, make_title, make_achievement, source
):
    """The error shows which IDs exist."""
    title = make_title()
    make_achievement(
        title_id=title.id, achievement_id="7", achievement_name="First Blood"
    )
    with pytest.raises(IconImportError, match="7: First Blood"):
        import_achievement_icon(title.id, "nope", source)


def test_script_reports_errors(app, db_session, source):
    """The script exits with the error message."""
    with patch.object(import_icon, "app", app):
        with pytest.raises(SystemExit, match="no game"):
            import_icon.main(["game", "999", source])


def test_script_imports_game_icon(
    app, db_session, make_title, source, capsys
):
    """The script imports and compresses an icon."""
    title = make_title(image_url=None)
    with patch.object(import_icon, "app", app):
        import_icon.main(["game", str(title.id), source])
    assert "Imported: /static/img/" in capsys.readouterr().out
