"""
Combine two entries of the same game that were not combined automatically.

This is needed if platforms name a game differently, or if both entries are
older than automatic combining.  Nothing is deleted: guides, showcases and
progress of both entries are kept.  To undo it, use
``scripts.uncombine_game``.

The IDs are the numbers in the address of a game, such as /games/title/12.
Uses the database configured by ``DATABASE`` (or the default one).

Usage:
    python -m scripts.combine_games 12 34 --dry-run   # preview only
    python -m scripts.combine_games 12 34             # write changes
"""

import argparse

from src import app
from src.helpers.game_matching import combine_titles
from src.helpers.platform import PLATFORM_ID_MAP
from src.models import db
from src.models.title import Title


def load_title(title_id: int) -> Title:
    """Return the title with the given ID, or exit if there is none."""
    title = db.session.get(Title, title_id)
    if title is None:
        raise SystemExit(f"There is no game with the ID {title_id}.")
    return title


def print_titles(titles: list[Title]) -> None:
    """Print the ID, name and platform of each title."""
    for title in titles:
        platform = PLATFORM_ID_MAP.get(title.platform, "unknown")
        print(f"  {title.id}: {title.name} ({platform})")


def main(argv: list[str] | None = None) -> None:
    """Parse arguments, combine the games and print the result."""
    parser = argparse.ArgumentParser(
        description="Combine two entries of the same game."
    )
    parser.add_argument(
        "main_id", type=int, help="ID of the game whose name and cover to keep"
    )
    parser.add_argument(
        "other_id", type=int, help="ID of the game to combine with it"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="show the result but do not write to the database",
    )
    args = parser.parse_args(argv)

    with app.app_context():
        main_title = load_title(args.main_id)
        try:
            combine_titles(main_title, load_title(args.other_id))
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
        db.session.flush()

        print("Would combine:" if args.dry_run else "Combined:")
        print_titles(main_title.game_titles())

        if args.dry_run:
            db.session.rollback()
        else:
            db.session.commit()


if __name__ == "__main__":
    main()
