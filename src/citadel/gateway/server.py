"""Listening on this machine, and running the app until somebody stops it."""

import socket
from typing import override

import uvicorn

from citadel.gateway.app import NoKeys, create_app

HOST = "127.0.0.1"
PATIENCE = 5  # seconds


class Server(uvicorn.Server):
    """uvicorn, which tells its address once it answers and can be stopped cleanly."""

    @override
    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets)
        for listener in sockets or []:
            port = listener.getsockname()[1]
            print(f"listening on http://{HOST}:{port}/mcp", flush=True)


def listen(port: int) -> socket.socket:
    """Take the port, or a free one for 0. Raises OSError if that isn't possible."""
    return socket.create_server((HOST, port))


def create_server() -> Server:
    """Return a server that nobody has a key for.

    ``run(sockets=[listener])`` answers requests until SIGTERM, Ctrl-C or ``should_exit``.
    """
    config = uvicorn.Config(
        create_app(NoKeys()),
        lifespan="on",
        # A WebSocket would be a second way in. Without it, asking for one is a request
        # like any other.
        ws="none",
        # Nobody may claim another origin with a header.
        proxy_headers=False,
        server_header=False,
        # A key that somebody puts into the path must not end up in a log.
        access_log=False,
        log_level="warning",
        # A client that never reads its answers would otherwise keep the server from stopping.
        timeout_graceful_shutdown=PATIENCE,
    )
    return Server(config)
