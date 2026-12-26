"""
Image cache helper module.

Images are downloaded by background threads.  A game library can contain
thousands of them, which must not hold up the page that shows the library.
"""

import hashlib
import logging
import os
import queue
import socket
import threading
import time

import requests
from flask import url_for

IMAGE_CACHE_DIR = os.path.join(os.path.dirname(__file__), "..", "static", "img")
DOWNLOAD_THREADS = 4
RETRY_AFTER = 60 * 60  # 1 hour

log = logging.getLogger(__name__)

_downloads: queue.Queue[tuple[str, str]] = queue.Queue()
_lock = threading.Lock()
# When the download to a path was last requested.  Keeps images that are
# waiting, or that failed, from being requested again on every page view.
_requested: dict[str, float] = {}
_threads: list[threading.Thread] = []
# When an immediate download of a path last failed.
_failed: dict[str, float] = {}


def get_image_path(image_url: str) -> str:
    """
    Return the local path of an image and cache the image if necessary.

    Returns immediately.  If the image is not cached yet it is downloaded in
    the background, and the path starts working once that is done.

    The filename is derived from the SHA-256 hash of the URL, which is stable
    across process restarts (unlike Python's built-in ``hash()``).

    The returned path is relative to the site root.  It gets stored in the
    database, so it must not contain the client-controlled ``Host`` header.
    """
    url_hash = hashlib.sha256(image_url.encode()).hexdigest()
    target_path = f"{IMAGE_CACHE_DIR}/{url_hash}"

    if not os.path.exists(target_path):
        _request_download(image_url, target_path)

    return url_for("static", filename=f"img/{url_hash}")


def fetch_image(image_url: str) -> bool:
    """
    Cache an image now and return whether it is available.

    For images that may not exist.  A failed download is not attempted again
    for a while.
    """
    url_hash = hashlib.sha256(image_url.encode()).hexdigest()
    target_path = f"{IMAGE_CACHE_DIR}/{url_hash}"
    if os.path.exists(target_path):
        return True

    with _lock:
        failed = _failed.get(target_path)
    if failed is not None and time.monotonic() - failed < RETRY_AFTER:
        return False

    try:
        _download(image_url, target_path)
    except (OSError, requests.RequestException) as exc:
        log.warning("Could not cache image %s: %s", image_url, exc)
        with _lock:
            _failed[target_path] = time.monotonic()
        return False
    return True


def _request_download(image_url: str, target_path: str) -> None:
    """Queue a download unless it was already requested recently."""
    now = time.monotonic()
    with _lock:
        requested = _requested.get(target_path)
        if requested is not None and now - requested < RETRY_AFTER:
            return
        _requested[target_path] = now
        # Started on first use, because threads do not survive the fork that
        # creates a worker process.
        while len(_threads) < DOWNLOAD_THREADS:
            thread = threading.Thread(target=_download_forever, daemon=True)
            _threads.append(thread)
            thread.start()
    _downloads.put((image_url, target_path))


def _download_forever() -> None:
    """Process queued downloads until the program exits."""
    while True:
        image_url, target_path = _downloads.get()
        try:
            _download(image_url, target_path)
        except (OSError, requests.RequestException) as exc:
            log.warning("Could not cache image %s: %s", image_url, exc)
        except Exception:  # One bad image must not end the thread.
            log.exception("Could not cache image %s", image_url)
        else:
            with _lock:
                _requested.pop(target_path, None)
        finally:
            _downloads.task_done()


def _download(image_url: str, target_path: str) -> None:
    """
    Download an image and hand it to the image compressor.

    The file appears under its final name only once it is complete.  A failed
    download therefore never leaves an empty or partial image in the cache.
    """
    os.makedirs(IMAGE_CACHE_DIR, exist_ok=True)
    partial_path = f"{target_path}.{os.getpid()}-{threading.get_ident()}"

    try:
        with requests.get(image_url, stream=True, timeout=10) as response:
            response.raise_for_status()
            with open(partial_path, "wb") as file:
                for block in response.iter_content(8192):
                    file.write(block)
        os.replace(partial_path, target_path)
    finally:
        if os.path.exists(partial_path):
            os.remove(partial_path)

    _notify_compressor(target_path)


def _notify_compressor(path: str) -> None:
    """Ask the compressor to shrink the image, which works without it too."""
    try:
        with socket.create_connection(("localhost", 9800), 5) as connection:
            connection.sendall(f"{path}\n".encode())
    except OSError as exc:
        log.warning("Image compressor is not reachable: %s", exc)


def try_get_image_path(image_url: str | None) -> str | None:
    """Return the cached image path, or ``None`` if there is no image.

    Use this where a missing image should not stop the page from loading.
    """
    if not image_url:
        return None
    try:
        return get_image_path(image_url)
    except OSError as exc:
        log.warning("Could not cache an image: %s", type(exc).__name__)
        return None
