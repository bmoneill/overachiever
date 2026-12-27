"""The bio that users write for their profile."""

from __future__ import annotations

MAX_BIO_LENGTH: int = 500


def normalise_bio(text: str) -> str:
    """
    Return a submitted bio as it is stored, without checking its length.

    Browsers send each line break as two characters, but count it as one for
    the ``maxlength`` of the field.  It becomes one here, so that both agree on
    the length of a bio.

    :param text: The bio from the form.
    """
    return text.replace("\r\n", "\n").strip()
