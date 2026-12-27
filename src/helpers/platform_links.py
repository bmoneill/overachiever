"""Links to the profile pages that the platforms have for their accounts."""

from urllib.parse import quote

from .platform import PLATFORM_PSN, PLATFORM_STEAM, PLATFORM_XBOX


def profile_url(platform: int, account_id: str, name: str) -> str:
    """
    Return the address of an account's profile page on its platform.

    Steam pages are addressed by the account ID, Xbox and PSN pages by the
    player's name.

    :param platform: One of the ``PLATFORM_*`` constants.
    :param account_id: The permanent ID of the account.
    :param name: The gamertag or online ID of the player.
    """
    templates = {
        PLATFORM_XBOX: ("https://www.xbox.com/en-US/play/user/{}", name),
        PLATFORM_STEAM: (
            "https://steamcommunity.com/profiles/{}",
            account_id,
        ),
        PLATFORM_PSN: ("https://profile.playstation.com/{}", name),
    }
    template, value = templates[platform]
    # Nothing is safe, so that the value cannot add to the path or the query.
    return template.format(quote(value, safe=""))
