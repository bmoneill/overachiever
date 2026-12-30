"""
Fetch user-supplied URLs without exposing the internal network.

Users can submit arbitrary URLs (e.g. guide links) that the server then
downloads.  A plain ``requests.get`` would let them reach loopback, private or
cloud-metadata addresses, or tie up a worker thread with a slow or endless
response.  :func:`fetch_public_text` guards against this:

* The destination address is checked at the moment each connection is opened,
  and the connection goes to exactly the address that was checked.  Redirects
  and DNS answers that change between lookups are therefore covered too.
* Only the usual ports for websites are contacted, so that the server cannot be
  used to look for other services.
* A deadline applies to the whole fetch, rather than to each socket read.  Only
  looking up host names and opening the last connection can go beyond it.
* Only the first part of the body is read, and nothing of the bodies that come
  with redirects.
"""

from __future__ import annotations

import functools
import ipaddress
import re
import socket
import threading
from collections.abc import Container
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.exceptions import NewConnectionError
from urllib3.poolmanager import PoolManager

SOCKET_TIMEOUT: float = 5
TOTAL_TIMEOUT: float = 5
MAX_BYTES: int = 1024 * 1024
MAX_REDIRECTS: int = 5
ALLOWED_PORTS: Container[int] = frozenset({80, 443})

_CHUNK_SIZE = 8192
_NAT64_PREFIX = ipaddress.IPv6Network("64:ff9b::/96")
# Has a host, but no credentials.  Libraries disagree about where the host ends
# if it is followed by a backslash.
_WEB_URL = re.compile(
    r"https?://[^\x00-\x20\x7f/?#\\@]+(?:[/?#][^\x00-\x1f\x7f]*)?",
    re.IGNORECASE,
)


class UnsafeURLError(Exception):
    """Raised when a URL must not be fetched or took too long to fetch."""


def is_public_address(address: str) -> bool:
    """
    Return ``True`` if ``address`` is a globally routable unicast IP address.

    IPv6 addresses that embed an IPv4 address are judged by the embedded one,
    since that is where the traffic ends up.

    :param address: An IPv4 or IPv6 address in text form.
    """
    ip = ipaddress.ip_address(address.partition("%")[0])
    if isinstance(ip, ipaddress.IPv6Address):
        embedded = ip.ipv4_mapped or ip.sixtofour
        if embedded is None and ip in _NAT64_PREFIX:
            embedded = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        if embedded is not None:
            ip = embedded
    return ip.is_global and not ip.is_multicast


def _resolve_public(host: str, port: int) -> list[str]:
    """
    Resolve ``host`` and return its addresses, all of which must be public.

    :raises UnsafeURLError: If any address is not public.
    :raises OSError: If the name cannot be resolved.
    """
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses = list(dict.fromkeys(str(info[4][0]) for info in infos))
    if not addresses or not all(map(is_public_address, addresses)):
        raise UnsafeURLError("URL does not point to a public address.")
    return addresses


class _Deadline:
    """Aborts the tracked socket once the total time allowed is over."""

    def __init__(self, seconds: float) -> None:
        self.expired = False
        self._sock: socket.socket | None = None
        self._timer = threading.Timer(seconds, self._expire)
        self._timer.daemon = True

    def __enter__(self) -> _Deadline:
        self._timer.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self._timer.cancel()

    def track(self, sock: socket.socket) -> None:
        """
        Make ``sock`` the one to abort when time runs out.

        The socket is kept rather than its connection, because a connection
        lets go of its socket before the body is read if the server is going
        to close it.
        """
        self._sock = sock
        self.check()

    def check(self) -> None:
        """
        Raise if the deadline has passed.

        :raises UnsafeURLError: If the total time allowed is over.
        """
        if self.expired:
            raise UnsafeURLError("URL took too long to respond.")

    def _expire(self) -> None:
        """Wake up any blocking read by shutting the socket down."""
        self.expired = True
        if self._sock is not None:
            try:
                self._sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass  # Already closed.


class _GuardedConnectionMixin:
    """Restricts a urllib3 connection to public addresses and a deadline."""

    def __init__(self, *args: Any, deadline: _Deadline, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._deadline = deadline

    def _new_conn(self) -> socket.socket:
        """Connect to an address that has been checked to be public."""
        if self.port not in ALLOWED_PORTS:
            raise UnsafeURLError("URL uses a port that is not allowed.")
        error: OSError | None = None
        try:
            for address in _resolve_public(self._dns_host, self.port):
                self._deadline.check()
                try:
                    return socket.create_connection(
                        (address, self.port), SOCKET_TIMEOUT
                    )
                except OSError as exc:
                    error = exc
        except OSError as exc:
            error = exc
        raise NewConnectionError(self, f"Connection failed: {error}")

    def connect(self) -> None:
        """Open the connection and place it under the deadline."""
        super().connect()
        self._deadline.track(self.sock)


class _GuardedHTTPConnection(_GuardedConnectionMixin, HTTPConnection):
    """Plain HTTP connection with the guard applied."""


class _GuardedHTTPSConnection(_GuardedConnectionMixin, HTTPSConnection):
    """HTTPS connection with the guard applied."""


class _GuardedPoolManager(PoolManager):
    """Pool manager whose pools only open guarded connections."""

    def __init__(self, *args: Any, deadline: _Deadline, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._deadline = deadline

    def _new_pool(
        self,
        scheme: str,
        host: str,
        port: int,
        request_context: dict[str, Any] | None = None,
    ) -> Any:
        """Create a connection pool that uses the guarded connection class."""
        pool = super()._new_pool(scheme, host, port, request_context)
        connection_cls = (
            _GuardedHTTPSConnection
            if scheme == "https"
            else _GuardedHTTPConnection
        )
        pool.ConnectionCls = functools.partial(
            connection_cls, deadline=self._deadline
        )
        return pool


class _GuardedAdapter(HTTPAdapter):
    """Requests adapter backed by :class:`_GuardedPoolManager`."""

    def __init__(self, deadline: _Deadline) -> None:
        self._deadline = deadline
        super().__init__()

    def init_poolmanager(
        self,
        connections: int,
        maxsize: int,
        block: bool = False,
        **pool_kwargs: Any,
    ) -> None:
        """Create the guarded pool manager used for every request."""
        self.poolmanager = _GuardedPoolManager(
            num_pools=connections,
            maxsize=maxsize,
            block=block,
            deadline=self._deadline,
            **pool_kwargs,
        )


class _GuardedSession(requests.Session):
    """Requests session that does not read the bodies of redirects."""

    def get_redirect_target(self, resp: requests.Response) -> str | None:
        """
        Return where ``resp`` redirects to, and discard its body if it does.

        Requests would otherwise load the whole body into memory, however large
        it is, before it follows the redirect.  It also does so if it is told
        not to follow redirects.

        :param resp: The response, whose body has not been read yet.
        """
        target = super().get_redirect_target(resp)
        if target is not None:
            resp.close()
            # Requests only reads a body that has not been set.
            resp._content = b""  # pylint: disable=protected-access
        return target


def _read_text(response: requests.Response) -> str:
    """Decode at most :data:`MAX_BYTES` of the response body."""
    body = bytearray()
    for chunk in response.iter_content(_CHUNK_SIZE):
        body += chunk
        if len(body) >= MAX_BYTES:
            break
    data = bytes(body[:MAX_BYTES])
    try:
        return data.decode(response.encoding or "utf-8", errors="replace")
    except LookupError:  # The server named an unknown charset.
        return data.decode("utf-8", errors="replace")


def fetch_public_text(url: str) -> str:
    """
    Download ``url`` from the public internet and return its text.

    The text is cut off after :data:`MAX_BYTES`.

    :param url: The ``http`` or ``https`` URL to fetch.
    :raises UnsafeURLError: If the URL is malformed, if it or anything it
        redirects to is not on the public internet or uses an unusual port, or
        if fetching takes longer than :data:`TOTAL_TIMEOUT` seconds.
    :raises requests.RequestException: If the request fails.
    """
    # This only covers the form of the URL.  Where it leads to is checked when
    # the connection is opened, since only then the address is known.
    if not _WEB_URL.fullmatch(url):
        raise UnsafeURLError("URL is not a plain web address.")

    with _Deadline(TOTAL_TIMEOUT) as deadline, _GuardedSession() as session:
        # Proxies from the environment would bypass the address check.
        session.trust_env = False
        session.max_redirects = MAX_REDIRECTS
        # Replaces the default adapters, so other schemes are refused.
        for prefix in ("http://", "https://"):
            session.mount(prefix, _GuardedAdapter(deadline))

        try:
            with session.get(
                url,
                headers={"User-Agent": "Overachiever/1.0"},
                stream=True,
                timeout=SOCKET_TIMEOUT,
            ) as response:
                response.raise_for_status()
                text = _read_text(response)
        except requests.RequestException:
            deadline.check()  # Report an aborted read as a timeout.
            raise
        # A body without a declared length just looks finished when aborted.
        deadline.check()
        return text
