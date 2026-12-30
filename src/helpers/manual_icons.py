"""
Manual import of game and achievement icons the platforms cannot provide.

Imported files are marked by their name.  Syncs never replace an address that
points at one, so an import stays until another one is made.
"""

import hashlib
import io
import os
from typing import Callable, Iterable
from urllib.parse import urlparse

import requests
from PIL import Image, UnidentifiedImageError

from ..models import db
from ..models.achievement import Achievement
from ..models.title import Title
from .image_cache import IMAGE_CACHE_DIR

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MANUAL_PATH = "/static/img/manual-"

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


def is_manual_icon(url: str | None) -> bool:
    """Return whether ``url`` is the address of an imported icon."""
    return url is not None and url.startswith(MANUAL_PATH)


def preferred_icon(urls: Iterable[str | None]) -> str | None:
    """Return the icon to show for something that is on several platforms.

    :param urls: The icon of each platform.
    :return: The first imported icon, or else the first one that is known.
    """
    known = [url for url in urls if url]
    return next(filter(is_manual_icon, known), known[0] if known else None)


def _install(data: bytes, compress: Compressor | None) -> str:
    """Write an image into the cache and return its path on the site."""
    os.makedirs(IMAGE_CACHE_DIR, exist_ok=True)
    # Named after the content, so that browsers do not keep showing an
    # earlier import.
    url = MANUAL_PATH + hashlib.sha256(data).hexdigest()
    target_path = os.path.join(IMAGE_CACHE_DIR, url.rsplit("/", 1)[1])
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
    return url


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
    title.image_url = _install(read_source(source), compress)
    db.session.commit()
    return title.image_url


def _find_achievement(title: Title, key: str) -> Achievement:
    """Return the achievement of ``title`` with the ID or name ``key``.

    If there is none, the other platforms of the same game are searched, since
    their achievements are shown under the same address.
    """
    titles = sorted(title.game_titles(), key=lambda t: t.id != title.id)
    for entry in titles:
        matches = (
            entry.achievements.filter_by(achievement_id=key).all()
            or entry.achievements.filter_by(achievement_name=key).all()
        )
        if matches:
            break
    if len(matches) == 1:
        return matches[0]
    problem = "Several achievements match" if matches else "No achievement is"
    choices = "\n".join(
        f"  {a.achievement_id}: {a.achievement_name}"
        for a in matches or [a for t in titles for a in t.achievements]
    )
    raise IconImportError(
        f"{problem} {key!r}. Use one of these IDs:\n{choices}"
    )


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
    row = _find_achievement(_get_title(title_id), achievement)
    row.image_url = _install(read_source(source), compress)
    db.session.commit()
    return row.image_url
