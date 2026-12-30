"""Emails about the password and email address of an existing account."""

from __future__ import annotations

from html import escape

from .email import send_email


def _page(content: str) -> str:
    """Return an HTML document in the style of the verification email."""
    return f"""<!doctype html>
<html>
  <body style="font-family: sans-serif; max-width: 560px; margin: auto;
               padding: 2rem; color: #cdd6f4; background: #1e1e2e;">
{content}
  </body>
</html>"""


def _send_link(
    to_address: str,
    username: str,
    subject: str,
    request: str,
    action: str,
    url: str,
) -> None:
    """
    Send an email that asks the user to open a link.

    :param to_address: The recipient's email address.
    :param username: The recipient's username.
    :param subject: The subject line.
    :param request: A sentence that says what was requested.
    :param action: The text of the button.
    :param url: The full address the button leads to.
    """
    notes = (
        "This link expires in one hour. If this wasn't you, you can safely "
        "ignore this email."
    )
    text = (
        f"Hi {username},\n\n"
        f"{request} To continue, visit the link below:\n\n"
        f"  {url}\n\n"
        f"{notes}\n\n"
        "— The OverAchiever Team"
    )
    html_url = escape(url)
    html = _page(f"""    <p>Hi {escape(username)},</p>
    <p>{escape(request)} Click the button below to continue.</p>
    <p style="text-align: center; margin: 2rem 0;">
      <a href="{html_url}"
         style="background: #cba6f7; color: #1e1e2e; padding: 0.75rem 1.5rem;
                border-radius: 6px; text-decoration: none; font-weight: bold;">
        {escape(action)}
      </a>
    </p>
    <p style="font-size: 0.85rem; color: #a6adc8;">
      Or copy this link into your browser:<br>
      <a href="{html_url}" style="color: #89b4fa;">{html_url}</a>
    </p>
    <p style="font-size: 0.85rem; color: #a6adc8;">{escape(notes)}</p>""")
    send_email(to_address, username, subject, text, html)


def send_password_reset_email(
    to_address: str, username: str, reset_url: str
) -> None:
    """
    Send the link for choosing a new password.

    :param to_address: The recipient's email address.
    :param username: The recipient's username.
    :param reset_url: The full address of the reset page.
    :raises Exception: Re-raises any error from the MailTrap client.
    """
    _send_link(
        to_address,
        username,
        "Reset your OverAchiever password",
        f"Someone asked to reset the password of your account {username}.",
        "Choose a new password",
        reset_url,
    )


def send_email_change_email(
    to_address: str, username: str, confirm_url: str
) -> None:
    """
    Send the link for confirming a new email address to that address.

    :param to_address: The new email address.
    :param username: The recipient's username.
    :param confirm_url: The full address of the confirmation page.
    :raises Exception: Re-raises any error from the MailTrap client.
    """
    _send_link(
        to_address,
        username,
        "Confirm your new OverAchiever email address",
        f"Someone asked to use this email address for the account {username}.",
        "Confirm this address",
        confirm_url,
    )


def send_email_changed_notice(to_address: str, username: str) -> None:
    """
    Tell the previous email address of an account that it was replaced.

    The new address is left out, in case it belongs to somebody else.

    :param to_address: The previous email address.
    :param username: The recipient's username.
    :raises Exception: Re-raises any error from the MailTrap client.
    """
    notice = (
        f"The account {username} now uses a different email address. "
        "If this wasn't you, please contact us. You can find our address in "
        "the Privacy Policy."
    )
    text = f"Hi {username},\n\n{notice}\n\n— The OverAchiever Team"
    html = _page(
        f"    <p>Hi {escape(username)},</p>\n    <p>{escape(notice)}</p>"
    )
    send_email(
        to_address,
        username,
        "Your OverAchiever email address was changed",
        text,
        html,
    )
