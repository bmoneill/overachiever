"""
Take an entry out of the game it was combined with.

This undoes ``scripts.combine_games`` as well as automatic combining.  The
entry is shown on its own again, with its own guides and progress.  If more
than two entries were combined, the others stay together.

The entry is not combined automatically again.  To find out the IDs of all
entries of a game, preview the change with the number in the address of the
game, such as /games/title/12.  Uses the database configured by ``DATABASE``
(or the default one).

Usage:
    python -m scripts.uncombine_game 34 --dry-run   # preview only
    python -m scripts.uncombine_game 34             # write changes
"""

import argparse

from scripts.combine_games import load_title, print_titles
from src import app
from src.helpers.game_matching import uncombine_title
from src.models import db


def main(argv: list[str] | None = None) -> None:
    """Parse arguments, separate the entry and print the result."""
    parser = argparse.ArgumentParser(
        description="Take an entry out of the game it was combined with."
    )
    parser.add_argument("title_id", type=int, help="ID of the entry")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="show the result but do not write to the database",
    )
    args = parser.parse_args(argv)

    with app.app_context():
        title = load_title(args.title_id)
        try:
            others = uncombine_title(title)
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc

        print("Would separate:" if args.dry_run else "Separated:")
        print_titles([title])
        print("from:")
        print_titles(others)

        if args.dry_run:
            db.session.rollback()
        else:
            db.session.commit()


if __name__ == "__main__":
    main()
