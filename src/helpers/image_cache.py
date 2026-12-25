"""
Image cache helper module.
"""

import contextlib
import hashlib
import logging
import os
import socket
import uuid

import requests
from flask import request

logger = logging.getLogger(__name__)

IMAGE_CACHE_DIR = os.path.join(os.path.dirname(__file__), "..", "static", "img")


def get_image_path(image_url: str) -> str:
    """
    Caches an image from the given URL if it does not exist and returns the path to the cached image.

    The filename is derived from the SHA-256 hash of the URL, which is stable
    across process restarts (unlike Python's built-in ``hash()``).

    Raises :class:`OSError` if the image cannot be downloaded or saved.  This
    includes every ``requests`` exception.
    """

    base = f"{request.host_url}/static/img"

    if not os.path.exists(IMAGE_CACHE_DIR):
        os.makedirs(IMAGE_CACHE_DIR)

    url_hash = hashlib.sha256(image_url.encode()).hexdigest()
    target_path = f"{IMAGE_CACHE_DIR}/{url_hash}"

    if not os.path.exists(target_path):
        # Other requests may be saving the same image, so write to a separate
        # file and move it into place only once it is complete.
        temp_path = f"{target_path}.{uuid.uuid4().hex}.tmp"
        try:
            with open(temp_path, "wb") as f:
                response = requests.get(image_url, stream=True, timeout=10)
                for block in response.iter_content(1024):
                    if not block:
                        break
                    f.write(block)
            os.replace(temp_path, target_path)
        except OSError:
            with contextlib.suppress(OSError):
                os.remove(temp_path)
            raise

        _request_compression(target_path)

    return f"{base}/{url_hash}"


def _request_compression(path: str) -> None:
    """Ask the compressor service to shrink an image.

    The image is usable without this, so failures are only logged.
    """
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.connect(("localhost", 9800))
        s.sendall(bytes(path, "utf-8") + b"\n")
    except OSError as exc:
        logger.warning("Could not reach the image compressor: %s", exc)
    finally:
        s.close()


def try_get_image_path(image_url: str | None) -> str | None:
    """Return the cached image path, or ``None`` if there is no image.

    Use this where a missing image should not stop the page from loading.
    """
    if not image_url:
        return None
    try:
        return get_image_path(image_url)
    except OSError as exc:
        logger.warning("Could not cache an image: %s", type(exc).__name__)
        return None
