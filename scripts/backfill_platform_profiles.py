"""
Store the names and pictures of platform accounts that are already linked.

Uses the database configured by ``DATABASE`` (or the default one) and needs
``OPENXBL_API_KEY``, ``STEAM_API_KEY`` and ``PSN_NPSSO`` for the accounts of
the respective platform.

Usage:
    python -m scripts.backfill_platform_profiles
"""

import argparse

from src import app
from src.helpers.platform_profile_backfill import backfill_platform_profiles


def main(argv: list[str] | None = None) -> None:
    """Parse arguments, run the backfill and print a summary."""
    parser = argparse.ArgumentParser(
        description="Store the names and pictures of platform accounts that "
        "are already linked."
    )
    parser.parse_args(argv)

    # Pictures are stored as site paths, which need a request context.
    with app.test_request_context():
        result = backfill_platform_profiles()

    print(f"Stored {result.saved} profiles.")
    if result.failed:
        print(f"{result.failed} requests failed. Run this again later.")


if __name__ == "__main__":
    main()
