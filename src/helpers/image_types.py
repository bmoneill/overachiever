"""Recognition of the type of cached images, whose names do not tell it."""

from __future__ import annotations

# What files of each type start with.
_SIGNATURES: dict[bytes, str] = {
    b"\xff\xd8\xff": "image/jpeg",
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"GIF8": "image/gif",
}


def get_image_type(path: str | None) -> str | None:
    """
    Return the media type of an image file.

    :param path: Where the file is, which does not have to exist.
    :return: ``None`` if there is no such file, or if its type is not known.
    """
    if path is None:
        return None
    try:
        with open(path, "rb") as file:
            start = file.read(12)
    except OSError:
        return None

    # The bytes in between hold the size of the file.
    if start[:4] == b"RIFF" and start[8:] == b"WEBP":
        return "image/webp"
    for signature, media_type in _SIGNATURES.items():
        if start.startswith(signature):
            return media_type
    return None
