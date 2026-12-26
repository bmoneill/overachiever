PLATFORM_PSN = 0
PLATFORM_XBOX = 1
PLATFORM_STEAM = 2

PLATFORM_ID_MAP: dict[int, str] = {
    PLATFORM_PSN: "psn",
    PLATFORM_XBOX: "xbox",
    PLATFORM_STEAM: "steam",
}

PLATFORM_NAME_MAP: dict[str, int] = {
    "psn": PLATFORM_PSN,
    "xbox": PLATFORM_XBOX,
    "steam": PLATFORM_STEAM,
}

# Platforms where a locked description marks an achievement as secret.
SECRET_WHEN_LOCKED: set[int] = {PLATFORM_PSN, PLATFORM_STEAM}

X360_MEDIA_TYPES = {
    "Xbox360Game",
    "XboxArcadeGame"
}


def steam_header_url(appid: str) -> str:
    """Return the usual address of a Steam game's header image."""
    base = "https://cdn.cloudflare.steamstatic.com/steam/apps"
    return f"{base}/{appid}/header.jpg"
