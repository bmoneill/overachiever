"""
Mark stored Steam achievements as hidden where that is missing.

Uses the database configured by ``DATABASE`` (or the default one) and needs
``STEAM_API_KEY``.

Usage:
    python -m scripts.backfill_hidden_achievements --dry-run   # preview only
    python -m scripts.backfill_hidden_achievements             # write changes
"""

import argparse
import logging

from src import app
from src.api.steam import SteamAchievementAPI
from src.helpers.hidden_backfill import backfill_hidden_achievements


def main(argv: list[str] | None = None) -> None:
    """Parse arguments, run the backfill and print a summary."""
    parser = argparse.ArgumentParser(
        description="Mark hidden Steam achievements as such."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="ask Steam but do not write to the database",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(message)s")

    with app.app_context():
        result = backfill_hidden_achievements(
            SteamAchievementAPI().get_hidden_achievement_ids,
            dry_run=args.dry_run,
        )

    verb = "Would update" if args.dry_run else "Updated"
    print(
        f"{verb} {result.updated} achievements, "
        f"{result.failed_titles} games failed."
    )


if __name__ == "__main__":
    main()
