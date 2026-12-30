"""
Email sending helper using the MailTrap API.

Configuration is driven entirely by environment variables:

Required
--------
MAILTRAP_API_KEY
    Your API token from https://mailtrap.io/api-tokens.

Optional
--------
MAILTRAP_SENDER_EMAIL
    The ``From`` address (default: ``noreply@overachiever.io``).
MAILTRAP_SENDER_NAME
    The ``From`` display name (default: ``OverAchiever``).
MAILTRAP_USE_SANDBOX
    ``true`` / ``1`` / ``yes`` routes mail through the MailTrap Email Sandbox
    (default: ``true``).  Set to ``false`` to send mail for real.
MAILTRAP_INBOX_ID
    Required when ``MAILTRAP_USE_SANDBOX`` is enabled, and must be empty
    otherwise.  The numeric inbox ID shown in your MailTrap sandbox settings.
"""

from __future__ import annotations

import os
from html import escape

import mailtrap as mt

from ..config import env_flag
from .rate_limit import allow

# Emails allowed per hour, to one address and overall.  They go to addresses
# that anyone can enter, so these limits are what protects strangers from being
# flooded, and our reputation as a sender.
MAX_EMAILS_PER_ADDRESS: int = 3
MAX_EMAILS_TOTAL: int = 30
# How many of them can be verification emails.  The rest is left for users who
# have an account already, however many others sign up.
MAX_VERIFICATION_EMAILS: int = 20


def _setting(name: str, default: str) -> str:
    """
    Return an environment variable, or ``default`` if it is unset or empty.

    :param name: Name of the environment variable.
    :param default: The value to use instead.
    """
    return os.environ.get(name, "").strip() or default


_SENDER_EMAIL: str = _setting(
    "MAILTRAP_SENDER_EMAIL", "noreply@overachiever.io"
)
_SENDER_NAME: str = _setting("MAILTRAP_SENDER_NAME", "OverAchiever")


def _get_client() -> mt.MailtrapClient:
    """
    Build a :class:`mailtrap.MailtrapClient` from environment variables.

    :raises KeyError: If ``MAILTRAP_API_KEY`` is not set.
    :return: A configured MailtrapClient instance.
    """
    api_key = os.environ["MAILTRAP_API_KEY"]
    use_sandbox = env_flag("MAILTRAP_USE_SANDBOX", default=True)
    inbox_id: str | None = os.environ.get("MAILTRAP_INBOX_ID") or None

    return mt.MailtrapClient(
        token=api_key,
        sandbox=use_sandbox,
        inbox_id=inbox_id,
    )


def _allow_address(to_address: str) -> bool:
    """Count an email to this address and return whether it is within limits."""
    return allow(f"email:{to_address.lower()}", MAX_EMAILS_PER_ADDRESS)


def reserve_email(to_address: str) -> bool:
    """
    Check that another email may be sent, and count it.

    Call this before sending the email, and before making any uncommitted
    changes (see :func:`src.helpers.rate_limit.allow`).

    :param to_address: The recipient's email address.
    :return: ``False`` if the email must not be sent.
    """
    return _allow_address(to_address) and allow("email", MAX_EMAILS_TOTAL)


def reserve_verification_email(to_address: str) -> bool:
    """
    Do the same as :func:`reserve_email` for a verification email.

    :param to_address: The recipient's email address.
    :return: ``False`` if the email must not be sent.
    """
    return (
        _allow_address(to_address)
        and allow("email-verification", MAX_VERIFICATION_EMAILS)
        and allow("email", MAX_EMAILS_TOTAL)
    )


def send_email(
    to_address: str, username: str, subject: str, text: str, html: str
) -> None:
    """
    Send an email via MailTrap.

    :param to_address: The recipient's email address.
    :param username: The recipient's username.
    :param subject: The subject line.
    :param text: The content as plain text.
    :param html: The content as an HTML document.
    :raises KeyError: If ``MAILTRAP_API_KEY`` is not configured.
    :raises Exception: Re-raises any error from the MailTrap client.
    """
    client = _get_client()
    mail = mt.Mail(
        sender=mt.Address(email=_SENDER_EMAIL, name=_SENDER_NAME),
        to=[mt.Address(email=to_address, name=username)],
        subject=subject,
        text=text,
        html=html,
    )
    client.send(mail)


def send_verification_email(
    to_address: str, username: str, verify_url: str
) -> None:
    """
    Send an email-verification message via MailTrap.

    :param to_address: The recipient's email address.
    :param username: The recipient's username, used in the greeting.
    :param verify_url: The full verification URL the user must click.
    :raises KeyError: If ``MAILTRAP_API_KEY`` is not configured.
    :raises Exception: Re-raises any error from the MailTrap client.
    """
    text_body = (
        f"Hi {username},\n\n"
        "Thanks for signing up for OverAchiever!\n\n"
        "Please verify your email address by visiting the link below. You need "
        "the password you signed up with:\n\n"
        f"  {verify_url}\n\n"
        "This link expires in 24 hours.\n\n"
        "If you didn't create an account, you can safely ignore this email.\n\n"
        "— The OverAchiever Team"
    )

    html_username = escape(username)
    html_url = escape(verify_url)
    html_body = f"""<!doctype html>
<html>
  <body style="font-family: sans-serif; max-width: 560px; margin: auto;
               padding: 2rem; color: #cdd6f4; background: #1e1e2e;">
    <h2 style="color: #cba6f7;">Welcome to OverAchiever, {html_username}!</h2>
    <p>Thanks for signing up. Click the button below to verify your
       email address and activate your account. You need the password you
       signed up with.</p>
    <p style="text-align: center; margin: 2rem 0;">
      <a href="{html_url}"
         style="background: #cba6f7; color: #1e1e2e; padding: 0.75rem 1.5rem;
                border-radius: 6px; text-decoration: none; font-weight: bold;">
        Verify my email
      </a>
    </p>
    <p style="font-size: 0.85rem; color: #a6adc8;">
      Or copy this link into your browser:<br>
      <a href="{html_url}" style="color: #89b4fa;">{html_url}</a>
    </p>
    <p style="font-size: 0.85rem; color: #a6adc8;">
      This link expires in 24 hours. If you didn't sign up, you can
      safely ignore this email.
    </p>
  </body>
</html>"""

    send_email(
        to_address,
        username,
        "Verify your OverAchiever email address",
        text_body,
        html_body,
    )
