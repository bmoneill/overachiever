"""
Add titles and descriptions to existing guides that are missing them.

Uses the database configured by ``DATABASE`` (or the default one).

Usage:
    python -m scripts.backfill_guide_metadata --dry-run   # preview only
    python -m scripts.backfill_guide_metadata             # write changes
"""

import argparse
import logging

from src import app
from src.helpers.guide_backfill import backfill_guide_metadata
from src.routes.games import fetch_url_metadata


def main(argv: list[str] | None = None) -> None:
    """Parse arguments, run the backfill and print a summary."""
    parser = argparse.ArgumentParser(
        description="Fill in missing guide titles and descriptions."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="load the URLs but do not write to the database",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(message)s")

    with app.app_context():
        result = backfill_guide_metadata(
            fetch_url_metadata, dry_run=args.dry_run
        )

    verb = "Would update" if args.dry_run else "Updated"
    print(
        f"{verb} {result.updated}, unchanged {result.unchanged}, "
        f"skipped {result.skipped}."
    )


if __name__ == "__main__":
    main()
