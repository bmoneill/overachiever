"""Comparison of names that platforms write differently."""

import unicodedata


def normalize_name(name: str | None) -> str:
    """Reduce a name to its letters and digits, ignoring case and accents.

    Symbols are removed before compatibility characters are replaced, because
    ``"™"`` would otherwise become ``"TM"``.

    :param name: The name of a game or achievement.
    :return: A key that is equal for equal names.  It is empty if the name has
        no letters or digits, in which case it must not be compared.
    """
    letters = "".join(filter(str.isalnum, name or ""))
    decomposed = unicodedata.normalize("NFKD", letters)
    return "".join(filter(str.isalnum, decomposed)).casefold()
