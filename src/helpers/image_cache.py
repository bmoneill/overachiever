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
from urllib.parse import urlsplit

import requests
from flask import url_for

IMAGE_CACHE_DIR = os.path.join(os.path.dirname(__file__), "..", "static", "img")
DOWNLOAD_THREADS = 4
RETRY_AFTER = 60 * 60  # 1 hour
# Seconds without an answer after which an immediate download gives up.
FETCH_TIMEOUT = 5
# How long immediate downloads avoid a server that could not be reached.
OUTAGE_PAUSE = 5 * 60  # 5 minutes
# Used if COMPRESSOR_PORT is not set.
DEFAULT_COMPRESSOR_PORT = 9800

log = logging.getLogger(__name__)

_downloads: queue.Queue[tuple[str, str]] = queue.Queue()
_lock = threading.Lock()
# When the download to a path was last requested.  Keeps images that are
# waiting, or that failed, from being requested again on every page view.
_requested: dict[str, float] = {}
_threads: list[threading.Thread] = []
# When an immediate download of a path last failed.
_failed: dict[str, float] = {}
# When an immediate download last could not reach a server, by host.
_unreachable: dict[str, float] = {}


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


def _target_path(image_url: str) -> str:
    """Return the path of the file that an image is cached in."""
    url_hash = hashlib.sha256(image_url.encode()).hexdigest()
    return f"{IMAGE_CACHE_DIR}/{url_hash}"


def _is_recent(moment: float | None, seconds: float) -> bool:
    """Return whether ``moment`` is less than ``seconds`` ago."""
    return moment is not None and time.monotonic() - moment < seconds


def check_image(image_url: str) -> bool | None:
    """
    Return whether an image is available, without downloading anything.

    An image that could not be downloaded, or whose server could not be
    reached, counts as unavailable for a while.

    :return: ``None`` if only a download can tell.
    """
    target_path = _target_path(image_url)
    if os.path.exists(target_path):
        return True

    with _lock:
        failed = _failed.get(target_path)
        unreachable = _unreachable.get(urlsplit(image_url).netloc)
    if _is_recent(failed, RETRY_AFTER) or _is_recent(unreachable, OUTAGE_PAUSE):
        return False
    return None


def fetch_image(image_url: str) -> bool:
    """
    Cache an image now and return whether it is available.

    For images that may not exist.  A failed download is not attempted again
    for a while.  If the server cannot be reached, none of its images are.
    """
    # Checked again here, because the answer may have changed while the
    # download was waiting for its turn.
    known = check_image(image_url)
    if known is not None:
        return known

    target_path = _target_path(image_url)
    try:
        _download(image_url, target_path, FETCH_TIMEOUT)
    except (requests.ConnectionError, requests.Timeout) as exc:
        host = urlsplit(image_url).netloc
        log.warning("Could not reach image server %s: %s", host, exc)
        with _lock:
            _unreachable[host] = time.monotonic()
        return False
    except (OSError, requests.RequestException) as exc:
        log.warning("Could not cache image %s: %s", image_url, exc)
        with _lock:
            _failed[target_path] = time.monotonic()
        return False
    return True


def file_name(image_url: str) -> str:
    """Return the name of the file that an image is cached in."""
    return os.path.basename(_target_path(image_url))


def refresh_image(image_url: str) -> bool:
    """
    Download an image now, even if it is cached.

    For images that can change without changing their URL.  A cached copy is
    kept if the download fails.

    :return: Whether the image was downloaded.
    """
    try:
        _download(image_url, _target_path(image_url), FETCH_TIMEOUT)
    except (OSError, requests.RequestException) as exc:
        log.warning("Could not cache image %s: %s", image_url, exc)
        return False
    return True


def remove_image(image_url: str) -> None:
    """Delete the cached copy of an image, if there is one."""
    try:
        os.remove(_target_path(image_url))
    except FileNotFoundError:
        pass
    except OSError as exc:
        log.warning("Could not delete a cached image: %s", exc)


def image_version(image_url: str) -> int | None:
    """
    Return a number that changes when the cached image is downloaded again.

    :return: ``None`` if the image is not cached.
    """
    try:
        return int(os.path.getmtime(_target_path(image_url)))
    except OSError:
        return None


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


def _download(image_url: str, target_path: str, timeout: float = 10) -> None:
    """
    Download an image and hand it to the image compressor.

    The file appears under its final name only once it is complete.  A failed
    download therefore never leaves an empty or partial image in the cache.

    :param timeout: How many seconds the server may take to respond.
    """
    os.makedirs(IMAGE_CACHE_DIR, exist_ok=True)
    partial_path = f"{target_path}.{os.getpid()}-{threading.get_ident()}"

    try:
        with requests.get(image_url, stream=True, timeout=timeout) as response:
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
        port = int(os.environ.get("COMPRESSOR_PORT") or DEFAULT_COMPRESSOR_PORT)
        with socket.create_connection(("localhost", port), 5) as connection:
            connection.sendall(f"{path}\n".encode())
    except (OSError, ValueError) as exc:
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
