"""
Xbox 360 achievement icons from Xbox's image server.

The API often reports no address for these icons, only the ID of the image.
"""

from concurrent.futures import Future, ThreadPoolExecutor, wait
from threading import Lock
from typing import Any

from .image_cache import check_image, fetch_image

# The same files are on image.xboxlive.com, which has no valid certificate.
_BASE_URL = "https://image-ssl.xboxlive.com/global"
DOWNLOAD_THREADS = 8
# How long a page may wait for icons, in seconds.
TIME_LIMIT = 3

# Shared by all requests, to limit the downloads of the whole process.
_executor = ThreadPoolExecutor(max_workers=DOWNLOAD_THREADS)
_lock = Lock()
# Downloads that are waiting or running, by address.
_pending: dict[str, Future[bool]] = {}


def x360_icon_url(title_id: int, image_id: int) -> str:
    """Return the address of an Xbox 360 achievement icon."""
    return f"{_BASE_URL}/t.{title_id:x}/ach/0/{image_id:x}"


def _download(url: str) -> Future[bool]:
    """Return the download of an image, starting it unless it is pending."""
    with _lock:
        future = _pending.get(url)
        if future is not None:
            return future
        future = _pending[url] = _executor.submit(fetch_image, url)
    # Outside the lock, because it runs at once if the download is done.
    future.add_done_callback(lambda _: _forget(url))
    return future


def _forget(url: str) -> None:
    """Remove a finished download."""
    with _lock:
        _pending.pop(url, None)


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

    # Checked before anything is queued, so that known images do not have to
    # wait for the downloads of other games.
    available = {url: check_image(url) for url in {url for _, url in missing}}
    downloads = {
        url: _download(url) for url, known in available.items() if known is None
    }
    # Unfinished downloads carry on, and a later sync finds their images.
    done, _ = wait(downloads.values(), timeout=TIME_LIMIT)
    for url, download in downloads.items():
        available[url] = download in done and download.result()

    for achievement, url in missing:
        if available[url]:
            achievement["imageResolved"] = url
