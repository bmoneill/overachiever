"""
Check that the site answers requests.  Docker runs this in the container.

It does not import the application, which would take longer than the check.

Usage:
    python -m scripts.healthcheck
"""

import http.client
import os

ADDRESS = "127.0.0.1"
PORT = 8001
# Seconds.  Shorter than the timeout in the Dockerfile, to report the reason.
TIMEOUT = 5


def get_host() -> str:
    """Return a host name that the site answers to.

    Requests for any other host are rejected, see src/helpers/trusted_hosts.py.
    """
    names = os.environ.get("TRUSTED_HOSTS", "").split(",")
    hosts = [name.strip().lstrip(".") for name in names if name.strip()]
    return hosts[0].encode("idna").decode() if hosts else "localhost"


def check(address: str = ADDRESS, port: int = PORT) -> None:
    """Request the health route.

    :param address: Address the site listens on.
    :param port: Port the site listens on.
    :raises SystemExit: If the site does not answer, or not with success.
    """
    connection = http.client.HTTPConnection(address, port, timeout=TIMEOUT)
    try:
        connection.request("GET", "/health", headers={"Host": get_host()})
        status = connection.getresponse().status
    except (OSError, http.client.HTTPException) as exc:
        raise SystemExit(f"No answer from the site: {exc!r}") from exc
    finally:
        connection.close()
    if status != 200:
        raise SystemExit(f"The site answered with status {status}.")


if __name__ == "__main__":
    check()
