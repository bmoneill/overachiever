"""
Import a missing or broken game or achievement icon.

Uses the database configured by ``DATABASE`` (or the default one).  The game
ID is the number in the game's ``/games/title/<id>`` address.

Usage:
    python -m scripts.import_icon game 148 <url-or-file>
    python -m scripts.import_icon achievement 62 "<id or name>" <url-or-file>
"""

import argparse

from scripts.image_compressor import compress_image
from src import app
from src.helpers.manual_icons import (
    IconImportError,
    import_achievement_icon,
    import_game_icon,
)


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    """Parse the command line."""
    parser = argparse.ArgumentParser(description="Import a missing icon.")
    kinds = parser.add_subparsers(dest="kind", required=True)

    game = kinds.add_parser("game", help="set the icon of a game")
    game.add_argument("title_id", type=int)

    achievement = kinds.add_parser(
        "achievement", help="set the icon of an achievement"
    )
    achievement.add_argument("title_id", type=int)
    achievement.add_argument("achievement", help="achievement ID or name")

    for subparser in (game, achievement):
        subparser.add_argument("source", help="image URL or local file")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    """Parse arguments, import the icon and print its address."""
    args = _parse_args(argv)

    with app.app_context():
        try:
            if args.kind == "game":
                url = import_game_icon(
                    args.title_id, args.source, compress_image
                )
            else:
                url = import_achievement_icon(
                    args.title_id,
                    args.achievement,
                    args.source,
                    compress_image,
                )
        except IconImportError as exc:
            raise SystemExit(str(exc)) from exc

    print(f"Imported: {url}")


if __name__ == "__main__":
    main()
