"""
Address of the client that sent a request, for rate limits.

Behind a reverse proxy, every connection comes from the proxy, which states the
address of the client in the ``X-Forwarded-For`` header.  Anyone who can reach
the application directly can send that header too, so it is ignored unless
``TRUSTED_PROXY_COUNT`` says how many proxies are in front.

If that setting is missing, connections from private addresses may well be from
a proxy.  Their address is then unknown, rather than shared by all visitors.
Otherwise one visitor could use up a limit for everybody.
"""

from __future__ import annotations

import ipaddress
import os

from flask import current_app, request

# The part of an IPv6 address that identifies a network.  A single customer of
# a provider can choose the rest freely.
_IPV6_PREFIX: int = 64


def get_trusted_proxy_count() -> int:
    """
    Return the number of proxies from ``TRUSTED_PROXY_COUNT``, by default 0.

    :raises RuntimeError: If the value is not a number.
    """
    value = os.environ.get("TRUSTED_PROXY_COUNT", "").strip()
    if not value:
        return 0
    if not value.isdecimal():
        raise RuntimeError(
            "TRUSTED_PROXY_COUNT must be the number of reverse proxies in "
            "front of the application, such as 1."
        )
    return int(value)


def _forwarded_address(proxies: int) -> str:
    """
    Return the address that the outermost trusted proxy was contacted from.

    Every proxy adds one address at the end.  Those before that were sent by
    the client, and may be made up.

    :param proxies: Number of trusted proxies.
    """
    header = ",".join(request.headers.getlist("X-Forwarded-For"))
    addresses = [address.strip() for address in header.split(",")]
    return addresses[-proxies] if len(addresses) >= proxies else ""


def get_client_address() -> str | None:
    """
    Return the address of the client, or its network in the case of IPv6.

    :return: The address, or ``None`` if it is not known.
    """
    proxies = current_app.config.get("TRUSTED_PROXY_COUNT", 0)
    source = _forwarded_address(proxies) if proxies else request.remote_addr
    try:
        address = ipaddress.ip_address(source or "")
    except ValueError:
        return None
    if address.version == 6 and address.ipv4_mapped:
        address = address.ipv4_mapped
    if not proxies and not address.is_global:
        return None
    if address.version == 6:
        network = ipaddress.ip_network((address, _IPV6_PREFIX), strict=False)
        return str(network)
    return str(address)
