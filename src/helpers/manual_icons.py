"""
Manual import of game and achievement icons the platforms cannot provide.

An imported image is stored in the image cache under the name a later sync
will look for, so that the sync does not undo the import.
"""

import hashlib
import io
import os
import re
from typing import Callable
from urllib.parse import urlparse

import requests
from PIL import Image, UnidentifiedImageError

from ..models import db
from ..models.achievement import Achievement
from ..models.title import Title
from ..models.xbox360icon import Xbox360Icon
from .image_cache import IMAGE_CACHE_DIR
from .platform import PLATFORM_STEAM, PLATFORM_XBOX, steam_header_url

MAX_IMAGE_BYTES = 5 * 1024 * 1024
_CACHED_PATH = re.compile(r"/static/img/([0-9a-f]{64})$")

Compressor = Callable[[str], None]


class IconImportError(Exception):
    """An icon could not be imported."""


def read_source(source: str) -> bytes:
    """
    Return the image at ``source``, which is an HTTP(S) URL or a local file.

    :raises IconImportError: If it cannot be read, is too large or is not an
        image.
    """
    try:
        if urlparse(source).scheme in ("http", "https"):
            with requests.get(source, stream=True, timeout=10) as response:
                response.raise_for_status()
                data = b""
                for block in response.iter_content(8192):
                    data += block
                    if len(data) > MAX_IMAGE_BYTES:
                        break
        else:
            with open(source, "rb") as file:
                data = file.read(MAX_IMAGE_BYTES + 1)
    except (OSError, requests.RequestException) as exc:
        raise IconImportError(f"Could not read {source}: {exc}") from exc

    if len(data) > MAX_IMAGE_BYTES:
        raise IconImportError("The image is larger than 5 MB.")
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.verify()
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise IconImportError(f"{source} is not a valid image.") from exc
    return data


def _cache_name(current_url: str | None, fallback_key: str) -> str:
    """
    Return the file name an image belongs under in the cache.

    :param current_url: The address stored in the database, if any.
    :param fallback_key: What to hash if there is no stored address.
    """
    if current_url:
        cached = _CACHED_PATH.search(urlparse(current_url).path)
        if cached:
            return cached.group(1)
    # A sync names the cached file after the platform's address.
    return hashlib.sha256((current_url or fallback_key).encode()).hexdigest()


def _install(data: bytes, name: str, compress: Compressor | None) -> str:
    """Write an image into the cache and return its path on the site."""
    os.makedirs(IMAGE_CACHE_DIR, exist_ok=True)
    target_path = os.path.join(IMAGE_CACHE_DIR, name)
    partial_path = f"{target_path}.{os.getpid()}-import"
    try:
        with open(partial_path, "wb") as file:
            file.write(data)
        if compress is not None:
            compress(partial_path)
        os.replace(partial_path, target_path)
    finally:
        if os.path.exists(partial_path):
            os.remove(partial_path)
    return f"/static/img/{name}"


def _store(
    row: Title | Achievement,
    source: str,
    fallback_key: str,
    compress: Compressor | None,
) -> str:
    """Install the image at ``source`` as the icon of ``row``."""
    data = read_source(source)
    name = _cache_name(row.image_url, fallback_key)
    path = _install(data, name, compress)
    # An address that already points at the cached file stays as it is.
    if not (row.image_url and _CACHED_PATH.search(row.image_url)):
        row.image_url = path
    return row.image_url


def _get_title(title_id: int) -> Title:
    """Return the title with the database ID ``title_id``."""
    title = db.session.get(Title, title_id)
    if title is None:
        raise IconImportError(f"There is no game with the ID {title_id}.")
    return title


def import_game_icon(
    title_id: int, source: str, compress: Compressor | None = None
) -> str:
    """
    Set the icon of a game.

    :param title_id: The number in the game's ``/games/title/<id>`` address.
    :param source: URL or local file of the image.
    :param compress: Shrinks the image file in place.
    :returns: The address now stored for the game.
    """
    title = _get_title(title_id)
    fallback_key = (
        steam_header_url(title.platform_title_id)
        if title.platform == PLATFORM_STEAM
        else source
    )
    url = _store(title, source, fallback_key, compress)
    db.session.commit()
    return url


def _find_achievement(title: Title, key: str) -> Achievement:
    """Return the achievement of ``title`` with the ID or name ``key``."""
    matches = title.achievements.filter_by(achievement_id=key).all()
    if not matches:
        matches = title.achievements.filter_by(achievement_name=key).all()
    if len(matches) == 1:
        return matches[0]
    problem = "Several achievements match" if matches else "No achievement is"
    choices = "\n".join(
        f"  {a.achievement_id}: {a.achievement_name}"
        for a in matches or title.achievements
    )
    raise IconImportError(f"{problem} {key!r}. Use one of these IDs:\n{choices}")


def import_achievement_icon(
    title_id: int,
    achievement: str,
    source: str,
    compress: Compressor | None = None,
) -> str:
    """
    Set the icon of an achievement.

    :param title_id: The number in the game's ``/games/title/<id>`` address.
    :param achievement: The platform's achievement ID, or the exact name.
    :param source: URL or local file of the image.
    :param compress: Shrinks the image file in place.
    :returns: The address now stored for the achievement.
    """
    title = _get_title(title_id)
    row = _find_achievement(title, achievement)
    url = _store(row, source, source, compress)

    # A manually added Xbox 360 icon would replace this one on the next sync.
    if (
        title.platform == PLATFORM_XBOX
        and title.platform_title_id.isdecimal()
        and row.achievement_id.isdecimal()
    ):
        name = _cache_name(url, source)
        Xbox360Icon.query.filter_by(
            title_id=int(title.platform_title_id),
            achievement_id=int(row.achievement_id),
        ).update({"url": f"img/{name}"})

    db.session.commit()
    return url
