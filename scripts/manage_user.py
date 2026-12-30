"""
Create a user, or verify the email address of an existing one.

Use this to get a first login if registration is disabled, or if no emails can
be sent.  No email is sent, and new users can log in right away.  The password
is asked for, so that it does not end up in the history of the shell.  Uses the
database configured by ``DATABASE`` (or the default one).

Usage:
    python -m scripts.manage_user create ben ben@example.com
    python -m scripts.manage_user verify ben
"""

import argparse
import getpass

from src import app
from src.helpers.account_lookup import find_by_username
from src.helpers.registration import (
    RegistrationError,
    check_details,
    create_user,
)
from src.models import db
from src.models.email_verification_token import EmailVerificationToken


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    """Parse the command line."""
    parser = argparse.ArgumentParser(description="Create or verify a user.")
    commands = parser.add_subparsers(dest="command", required=True)

    create = commands.add_parser("create", help="create a verified user")
    create.add_argument("username")
    create.add_argument("email", help="email address")

    verify = commands.add_parser(
        "verify", help="let a user log in without the verification email"
    )
    verify.add_argument("username")
    return parser.parse_args(argv)


def _create(username: str, email: str) -> None:
    """Ask for a password and create a user who can log in."""
    password = getpass.getpass("Password: ")
    if getpass.getpass("Repeat password: ") != password:
        raise SystemExit("The passwords are not the same.")
    try:
        email = check_details(username, email, password)
        user = create_user(username, email, password)
    except RegistrationError as exc:
        raise SystemExit(str(exc)) from exc
    user.email_verified = True
    db.session.commit()
    print(f"Created: {username}")


def _verify(username: str) -> None:
    """Mark the email address of a user as verified."""
    user = find_by_username(username)
    if user is None:
        raise SystemExit(f"There is no user named {username}.")
    user.email_verified = True
    EmailVerificationToken.query.filter_by(user_id=user.id).delete()
    db.session.commit()
    print(f"Verified: {user.username} ({user.email})")


def main(argv: list[str] | None = None) -> None:
    """Parse arguments and create or verify the user."""
    args = _parse_args(argv)

    with app.app_context():
        if args.command == "create":
            _create(args.username, args.email)
        else:
            _verify(args.username)


if __name__ == "__main__":
    main()
