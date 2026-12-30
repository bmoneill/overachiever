"""
List the guides that users have reported, and remove guides.

Removing a guide also deletes its ratings and reports, and cannot be undone.
If a guide can stay, dismiss its reports so that it is no longer listed.  Users
can then report it again.

Uses the database configured by ``DATABASE`` (or the default one).

Usage:
    python -m scripts.moderate_guides list
    python -m scripts.moderate_guides remove 12 --dry-run   # preview only
    python -m scripts.moderate_guides remove 12             # write changes
    python -m scripts.moderate_guides dismiss 12
"""

import argparse

from src import app
from src.helpers.guide_deletion import delete_guide
from src.helpers.guide_reports import dismiss_reports, get_reported_guides
from src.helpers.platform import PLATFORM_ID_MAP
from src.models import db
from src.models.guide import Guide


def load_guide(guide_id: int) -> Guide:
    """Return the guide with the given ID, or exit if there is none."""
    guide = db.session.get(Guide, guide_id)
    if guide is None:
        raise SystemExit(f"There is no guide with the ID {guide_id}.")
    return guide


def _printable(text: str | None, length: int) -> str:
    """Return the start of a text from a user, without control characters.

    Terminals would otherwise follow the instructions that it can contain.
    """
    return "".join(
        c if c.isprintable() else "?" for c in (text or "-")[:length]
    )


def print_guide(guide: Guide) -> None:
    """Print what a guide is, and who submitted it for which game."""
    platform = PLATFORM_ID_MAP.get(guide.platform_id, "unknown")
    game = f"{guide.game_name or guide.title_id} ({platform})"
    for label, text, length in (
        ("Link", guide.url, Guide.MAX_URL_LENGTH),
        ("Title", guide.title, Guide.MAX_TITLE_LENGTH),
        ("Note", guide.note, Guide.MAX_NOTE_LENGTH),
        ("Game", game, Guide.MAX_TITLE_LENGTH),
        ("Author", guide.author, Guide.MAX_TITLE_LENGTH),
    ):
        print(f"  {label + ':':<8}{_printable(text, length)}")


def list_reported() -> None:
    """Print all guides that were reported."""
    reported = get_reported_guides()
    if not reported:
        print("No guides have been reported.")
    for entry in reported:
        print(
            f"Guide {entry.guide.id}, reports: {entry.reports}, "
            f"last on {entry.last_reported[:10]}"
        )
        print_guide(entry.guide)


def remove(guide_id: int, dry_run: bool) -> None:
    """Delete a guide, or only show it."""
    guide = load_guide(guide_id)
    print("Would remove:" if dry_run else "Removing:")
    print_guide(guide)
    if not dry_run:
        delete_guide(guide_id)
        db.session.commit()
        print("Removed.")


def dismiss(guide_id: int) -> None:
    """Delete the reports of a guide."""
    load_guide(guide_id)
    count = dismiss_reports(guide_id)
    db.session.commit()
    print(f"Dismissed reports: {count}")


def main(argv: list[str] | None = None) -> None:
    """Parse arguments and run the chosen command."""
    parser = argparse.ArgumentParser(
        description="List reported guides, and remove guides."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="show all guides that were reported")
    remove_parser = commands.add_parser("remove", help="delete a guide")
    remove_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="show the guide but do not delete it",
    )
    dismiss_parser = commands.add_parser(
        "dismiss", help="delete the reports of a guide that can stay"
    )
    for subparser in (remove_parser, dismiss_parser):
        subparser.add_argument("guide_id", type=int, help="ID of the guide")
    args = parser.parse_args(argv)

    with app.app_context():
        if args.command == "list":
            list_reported()
        elif args.command == "remove":
            remove(args.guide_id, args.dry_run)
        else:
            dismiss(args.guide_id)


if __name__ == "__main__":
    main()
