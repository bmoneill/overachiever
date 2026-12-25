"""
Image cache helper module.
"""

import hashlib
import os
import socket

import requests
from flask import url_for

IMAGE_CACHE_DIR = os.path.join(os.path.dirname(__file__), "..", "static", "img")


def get_image_path(image_url: str) -> str:
    """
    Caches an image from the given URL if it does not exist and returns the path to the cached image.

    The filename is derived from the SHA-256 hash of the URL, which is stable
    across process restarts (unlike Python's built-in ``hash()``).

    The returned path is relative to the site root.  It gets stored in the
    database, so it must not contain the client-controlled ``Host`` header.
    """

    if not os.path.exists(IMAGE_CACHE_DIR):
        os.makedirs(IMAGE_CACHE_DIR)

    url_hash = hashlib.sha256(image_url.encode()).hexdigest()
    target_path = f"{IMAGE_CACHE_DIR}/{url_hash}"

    if not os.path.exists(target_path):
        with open(target_path, "wb") as f:
            response = requests.get(image_url, stream=True, timeout=10)
            for block in response.iter_content(1024):
                if not block:
                    break
                f.write(block)

        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.connect(("localhost", 9800))
        s.sendall(bytes(target_path, "utf-8") + b"\n")
        s.close()

    return url_for("static", filename=f"img/{url_hash}")
