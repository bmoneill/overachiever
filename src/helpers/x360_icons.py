"""
Xbox 360 achievement icons from Xbox's image server.

The API often reports no address for these icons, only the ID of the image.
"""

from concurrent.futures import ThreadPoolExecutor, wait
from typing import Any

from .image_cache import fetch_image

# The server offers no usable HTTPS.
_BASE_URL = "http://image.xboxlive.com/global"
DOWNLOAD_THREADS = 8
# How long a page may wait for icons, in seconds.
TIME_LIMIT = 10


def x360_icon_url(title_id: int, image_id: int) -> str:
    """Return the address of an Xbox 360 achievement icon."""
    return f"{_BASE_URL}/t.{title_id:x}/ach/0/{image_id:x}"


def fill_x360_icons(title_id: str, achievements: list[dict[str, Any]]) -> None:
    """
    Set ``imageResolved`` on raw achievements that have no icon address.

    Only addresses whose image could be downloaded are set, so that the other
    achievements keep the usual fallbacks.  Images that are not done within
    the time limit are picked up by a later sync.

    :param title_id: The platform's ID of the game.
    :param achievements: Achievement dicts as returned by the API.
    """
    if not title_id.isdecimal():
        return
    missing = [
        (a, x360_icon_url(int(title_id), a["imageId"]))
        for a in achievements
        if not a.get("imageResolved")
        and isinstance(a.get("imageId"), int)
        and a["imageId"] >= 0
    ]
    if not missing:
        return

    executor = ThreadPoolExecutor(max_workers=DOWNLOAD_THREADS)
    try:
        downloads = {url: executor.submit(fetch_image, url) for _, url in missing}
        done, _ = wait(downloads.values(), timeout=TIME_LIMIT)
        for achievement, url in missing:
            if downloads[url] in done and downloads[url].result():
                achievement["imageResolved"] = url
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
