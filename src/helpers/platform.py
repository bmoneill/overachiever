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

# The column of ``users`` that holds the linked account of each platform.
ACCOUNT_COLUMNS: dict[int, str] = {
    PLATFORM_XBOX: "xuid",
    PLATFORM_STEAM: "steam_id",
    PLATFORM_PSN: "psn_id",
}

# Platforms where a locked description marks an achievement as secret.
SECRET_WHEN_LOCKED: set[int] = {PLATFORM_PSN, PLATFORM_STEAM}

X360_MEDIA_TYPES = {"Xbox360Game", "XboxArcadeGame"}
