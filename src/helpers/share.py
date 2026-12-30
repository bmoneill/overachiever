"""
Links and post text for sharing progress on X and Facebook.

Also builds the public address of a page, see :func:`public_url`.

X lets a link fill in the text of a post.  Facebook does not: it builds a
preview from the Open Graph tags of the shared page, so the page to be shared
describes the progress itself, and the text is offered for copying.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from urllib.parse import urlencode

from flask import url_for

# Where the application is served when it runs locally (see compose.yaml).
DEFAULT_PUBLIC_BASE_URL = "http://localhost:8001"

X_INTENT_URL = "https://x.com/intent/tweet"
FACEBOOK_SHARER_URL = "https://www.facebook.com/sharer/sharer.php"

PLATFORM_LABELS: dict[str, str] = {
    "psn": "PlayStation",
    "steam": "Steam",
    "xbox": "Xbox",
}

# X allows 280, counts every link as 23 and adds a space before it.
X_TEXT_LIMIT = 280 - 23 - 1
# The characters X counts once.  All others count twice.
_X_SINGLE_WEIGHT = ((0, 4351), (8192, 8205), (8208, 8223), (8242, 8247))


@dataclass(frozen=True)
class ShareLinks:
    """
    Everything needed to offer sharing one piece of progress.

    :param text: The text of the post.
    :param page_url: Absolute URL of the page that is shared.
    :param x_url: Opens X with the text and page filled in.
    :param facebook_url: Opens Facebook with the page attached.
    """

    text: str
    page_url: str
    x_url: str
    facebook_url: str


def platform_label(platform: str) -> str:
    """Return the display name of the platform with the slug ``platform``."""
    return PLATFORM_LABELS.get(platform, platform.capitalize())


def achievement_noun(platform: str) -> str:
    """Return what the platform calls an achievement."""
    return "trophy" if platform == "psn" else "achievement"


def completion_percentage(unlocked: int, total: int) -> int:
    """
    Return how much of a game is completed, in whole percent.

    Rounds down, so that only a completed game reads 100%.

    :param unlocked: Number of unlocked achievements.
    :param total: Number of achievements the game has.
    """
    if total <= 0:
        return 0
    return min(unlocked * 100 // total, 100)


def _x_weight(character: str) -> int:
    """Return how much of X's length limit a character uses."""
    code = ord(character)
    single = any(low <= code <= high for low, high in _X_SINGLE_WEIGHT)
    return 1 if single else 2


def fit_for_x(text: str) -> str:
    """Return ``text``, shortened if a post with a link could not hold it."""
    if sum(map(_x_weight, text)) <= X_TEXT_LIMIT:
        return text

    ellipsis = "…"
    remaining = X_TEXT_LIMIT - _x_weight(ellipsis)
    end = 0
    for character in text:
        remaining -= _x_weight(character)
        if remaining < 0:
            break
        end += 1
    return text[:end].rstrip() + ellipsis


def achievement_post_text(
    achievement_name: str, game_name: str, platform: str
) -> str:
    """Return the text of a post about one unlocked achievement."""
    return (
        f"I unlocked the “{achievement_name}” {achievement_noun(platform)} "
        f"in {game_name} on {platform_label(platform)}!"
    )


def completion_post_text(
    game_name: str, platform: str, unlocked: int, total: int
) -> str:
    """Return the text of a post about the completion of a game."""
    noun = achievement_noun(platform)
    plural = "trophies" if noun == "trophy" else "achievements"
    return (
        f"I've completed {completion_percentage(unlocked, total)}% of "
        f"{game_name} ({unlocked}/{total} {plural}) on "
        f"{platform_label(platform)}."
    )


def public_url(endpoint: str, **values: str) -> str:
    """
    Return the absolute URL of a route, as other websites should see it.

    Use this for links in emails too.  The host and scheme of a request are not
    reliable for that, since a proxy or the visitor may have chosen them.  The
    address of the site is taken from ``PUBLIC_BASE_URL``, which has to be set
    if the site is public, and is ``DEFAULT_PUBLIC_BASE_URL`` otherwise.

    :param endpoint: Name of the route.
    :param values: Arguments of the route.
    """
    base = os.environ.get("PUBLIC_BASE_URL", "").strip().rstrip("/")
    path = url_for(endpoint, _external=False, **values)
    return (base or DEFAULT_PUBLIC_BASE_URL) + path


def build_share_links(text: str, page_url: str) -> ShareLinks:
    """Return the links which share ``page_url`` with the text ``text``."""
    x_query = urlencode({"text": fit_for_x(text), "url": page_url})
    return ShareLinks(
        text=text,
        page_url=page_url,
        x_url=f"{X_INTENT_URL}?{x_query}",
        facebook_url=f"{FACEBOOK_SHARER_URL}?{urlencode({'u': page_url})}",
    )
