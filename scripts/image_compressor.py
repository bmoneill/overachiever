"""
Standalone image compression service.

Listens on a local TCP port and accepts newline-delimited file paths.
Each received path is queued for compression. A bounded thread pool
processes the queue, ensuring no more than MAX_WORKERS images are
compressed concurrently.

Usage:
    python -m scripts.image_compressor          # uses defaults
    COMPRESSOR_PORT=9801 COMPRESSOR_WORKERS=2 python -m scripts.image_compressor

The companion helper (src/helpers/image_cache.py) can send paths to this
service instead of spawning ad-hoc threads.

Protocol (TCP, plain text):
    • Client connects and sends one or more file paths, each terminated
      by a newline (``\\n``).
    • The server responds with ``QUEUED <path>\\n`` for every path that
      was successfully enqueued, or ``ERROR <message>\\n`` if the path
      was rejected (e.g. file does not exist).
    • The client may close the connection at any time; the already-queued
      items will still be processed.
"""

import errno
import logging
import os
import queue
import secrets
import selectors
import signal
import socket
import threading
import time
from types import FrameType

from PIL import Image

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

PORT: int = int(os.environ.get("COMPRESSOR_PORT", "9800"))
HOST: str = os.environ.get("COMPRESSOR_HOST", "127.0.0.1")

# Maximum number of images that can be compressed at the same time.
MAX_WORKERS: int = int(os.environ.get("COMPRESSOR_WORKERS", "4"))

# Process ID of the parent to stop with, or 0 to run until stopped.  start.sh
# sets it to that of gunicorn.
PARENT_PID: int = int(os.environ.get("COMPRESSOR_PARENT_PID") or 0)

# Seconds to wait for the port to become free.
BIND_TIMEOUT: float = 10

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("image_compressor")

# ---------------------------------------------------------------------------
# Compression logic
# ---------------------------------------------------------------------------

# Larger images are scaled down to this height in pixels.
MAX_HEIGHT: int = 128

# Where the site keeps the images it downloads.
IMAGE_DIR: str = os.path.join(
    os.path.dirname(__file__), "..", "src", "static", "img"
)

# Ending of the files that images are written to until they are complete.
PARTIAL_SUFFIX: str = ".compressing"
# Seconds after which such a file is not being written anymore.
ABANDONED_AFTER: int = 60 * 60


def _shrink(img: Image.Image) -> Image.Image:
    """Return *img* at no more than ``MAX_HEIGHT``.

    The mode is ``RGBA`` if any part of it is transparent, or else ``RGB``.
    """
    small = img.convert("RGBA" if img.has_transparency_data else "RGB")
    if small.mode == "RGBA" and small.getchannel("A").getextrema()[0] == 255:
        # Many images could be transparent, but are not.
        small = small.convert("RGB")
    if small.height <= MAX_HEIGHT:
        return small
    width = max(1, int(MAX_HEIGHT * small.width / small.height))
    return small.resize((width, MAX_HEIGHT))


def _is_same_file(image_path: str, opened: os.stat_result) -> bool:
    """Return whether *image_path* is still the file that was opened."""
    try:
        return os.path.samestat(os.stat(image_path), opened)
    except FileNotFoundError:
        return False


def compress_image(image_path: str, quality: int = 70) -> None:
    """Replace *image_path* with a smaller version of the image.

    It becomes a JPEG, or a PNG if it is transparent.  Browsers tell them apart
    by their content, since the names of cached images have no extension.

    The new version is complete before it takes the place of the old one, so
    nobody can receive a part of it.  Nothing happens if the site has replaced
    or deleted the image in the meantime.
    """
    # The name cannot be guessed, because everything in the cache is served.
    partial_path = f"{image_path}.{secrets.token_hex(8)}{PARTIAL_SUFFIX}"
    # Open until the end, so that no new file can look like this one.
    with open(image_path, "rb") as file, Image.open(file) as img:
        opened = os.fstat(file.fileno())
        small = _shrink(img)
        try:
            if small.mode == "RGBA":
                small.save(partial_path, "PNG", optimize=True)
            else:
                small.save(partial_path, "JPEG", optimize=True, quality=quality)
            os.chmod(partial_path, opened.st_mode & 0o777)
            if _is_same_file(image_path, opened):
                os.replace(partial_path, image_path)
        finally:
            if os.path.exists(partial_path):
                os.remove(partial_path)


def remove_abandoned_files(directory: str) -> None:
    """Delete what a compressor that was killed has left in *directory*."""
    if not os.path.isdir(directory):
        return
    for name in os.listdir(directory):
        if not name.endswith(PARTIAL_SUFFIX):
            continue
        path = os.path.join(directory, name)
        try:
            if time.time() - os.path.getmtime(path) > ABANDONED_AFTER:
                os.remove(path)
        except OSError as exc:
            log.warning("Could not delete %s: %s", path, exc)


# ---------------------------------------------------------------------------
# Worker pool
# ---------------------------------------------------------------------------

# Unbounded queue – we never want the TCP handler to block on put().
work_queue: queue.Queue[str | None] = queue.Queue()


def _worker(worker_id: int) -> None:
    """Loop forever, pulling paths from *work_queue* and compressing them.

    A ``None`` sentinel causes the worker to exit cleanly.
    """
    log.info("Worker %d started.", worker_id)
    while True:
        path = work_queue.get()
        if path is None:
            log.info("Worker %d shutting down.", worker_id)
            work_queue.task_done()
            break
        try:
            log.info("Worker %d compressing: %s", worker_id, path)
            compress_image(path)
            log.info("Worker %d finished: %s", worker_id, path)
        except Exception:
            log.exception("Worker %d failed to compress: %s", worker_id, path)
        finally:
            work_queue.task_done()


# ---------------------------------------------------------------------------
# TCP server (non-blocking via selectors so we can shut down cleanly)
# ---------------------------------------------------------------------------

_selector = selectors.DefaultSelector()
_running = True


def _accept(server_sock: socket.socket) -> None:
    """Accept a new client connection and register it for reading."""
    conn, addr = server_sock.accept()
    conn.setblocking(False)
    log.info("Connection from %s", addr)
    # Attach a bytearray buffer to accumulate partial reads.
    _selector.register(conn, selectors.EVENT_READ, data=bytearray())


def _read(conn: socket.socket, buf: bytearray) -> None:
    """Read available data from *conn*, enqueue complete lines."""
    try:
        data = conn.recv(4096)
    except ConnectionResetError:
        data = b""

    if not data:
        _selector.unregister(conn)
        conn.close()
        return

    buf.extend(data)

    # Process every complete newline-delimited message.
    while b"\n" in buf:
        line, _, remaining = buf.partition(b"\n")
        buf.clear()
        buf.extend(remaining)

        path = line.decode("utf-8", errors="replace").strip()
        if not path:
            continue

        if not os.path.isfile(path):
            _safe_send(conn, f"ERROR File not found: {path}\n")
            log.warning("Rejected (not found): %s", path)
            continue

        work_queue.put(path)
        _safe_send(conn, f"QUEUED {path}\n")
        log.info("Queued: %s (backlog ~%d)", path, work_queue.qsize())


def _safe_send(conn: socket.socket, message: str) -> None:
    """Best-effort send; swallow errors if the client already disconnected."""
    try:
        conn.sendall(message.encode("utf-8"))
    except OSError:
        pass


def _shutdown(_signum: int = 0, _frame: FrameType | None = None) -> None:
    """Signal handler: ask the event loop and workers to stop."""
    global _running
    if not _running:
        return
    _running = False
    log.info("Shutdown requested.")


def _parent_is_gone() -> bool:
    """Return whether the process that started the compressor has ended.

    This also notices a parent that was killed and could not tell anyone,
    because the system then gives the compressor another parent.
    """
    return PARENT_PID != 0 and os.getppid() != PARENT_PID


def _listen() -> socket.socket:
    """Open the listening socket.

    After a quick restart, the previous compressor may not have noticed yet that
    it should stop, so a port that is in use is tried again for a while.
    """
    deadline = time.monotonic() + BIND_TIMEOUT
    while True:
        server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            server_sock.bind((HOST, PORT))
            server_sock.listen()
            return server_sock
        except OSError as exc:
            server_sock.close()
            if exc.errno != errno.EADDRINUSE or time.monotonic() > deadline:
                raise
        time.sleep(0.2)


def serve() -> None:
    """Start the TCP server and worker threads, then loop until shutdown."""
    global _running

    # -- Start worker threads ------------------------------------------------
    workers: list[threading.Thread] = []
    for i in range(MAX_WORKERS):
        t = threading.Thread(target=_worker, args=(i,), daemon=True)
        t.start()
        workers.append(t)

    # -- Create and register the listening socket ----------------------------
    server_sock = _listen()
    server_sock.setblocking(False)
    _selector.register(server_sock, selectors.EVENT_READ, data=None)

    log.info(
        "Image compressor listening on %s:%d with %d workers.",
        HOST,
        PORT,
        MAX_WORKERS,
    )

    remove_abandoned_files(IMAGE_DIR)

    # -- Event loop ----------------------------------------------------------
    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    try:
        while _running:
            events = _selector.select(timeout=0.5)
            for key, _ in events:
                if key.data is None:
                    # This is the server socket – accept a new connection.
                    _accept(key.fileobj)
                else:
                    # This is a client socket – read data.
                    _read(key.fileobj, key.data)
            if _parent_is_gone():
                _shutdown()
    finally:
        log.info("Closing server socket.")
        _selector.unregister(server_sock)
        server_sock.close()

        # Close any lingering client connections.
        for key in list(_selector.get_map().values()):
            _selector.unregister(key.fileobj)
            key.fileobj.close()
        _selector.close()

        # Send poison pills so workers exit, then wait for them.
        for _ in workers:
            work_queue.put(None)
        for t in workers:
            t.join()

        log.info("All workers stopped. Goodbye.")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    serve()
