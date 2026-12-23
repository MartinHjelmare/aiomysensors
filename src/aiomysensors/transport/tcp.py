"""Provide a TCP transport."""

import asyncio
import logging
import socket

from . import StreamTransport

LOGGER = logging.getLogger(__name__)

CONNECT_TIMEOUT = 10  # seconds
HAPPY_EYEBALLS_DELAY = 0.25  # seconds

# A gateway that does not answer is found after about
# KEEPALIVE_IDLE + KEEPALIVE_INTERVAL * KEEPALIVE_COUNT seconds.
KEEPALIVE_IDLE = 60
KEEPALIVE_INTERVAL = 10
KEEPALIVE_COUNT = 3
KEEPALIVE_TIMEOUT = KEEPALIVE_IDLE + KEEPALIVE_INTERVAL * KEEPALIVE_COUNT


class TCPTransport(StreamTransport):
    """Represent a TCP transport.

    TCP keepalive is on. If the gateway goes away without closing the connection,
    for example after a power loss, read raises TransportFailedError after about
    90 seconds.
    """

    def __init__(self, host: str, port: int = 5003) -> None:
        """Set up TCP transport."""
        super().__init__()
        self.host = host
        self.port = port

    async def _open_connection(
        self,
    ) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        """Open the stream connection."""
        try:
            async with asyncio.timeout(CONNECT_TIMEOUT):
                reader_writer_pair: tuple[
                    asyncio.StreamReader,
                    asyncio.StreamWriter,
                ] = await asyncio.open_connection(
                    host=self.host,
                    port=self.port,
                    # Try the next address of the host if one does not answer.
                    happy_eyeballs_delay=HAPPY_EYEBALLS_DELAY,
                )
        except TimeoutError as err:
            # The error from asyncio.timeout has no message.
            raise TimeoutError(
                f"Connection to {self.host}:{self.port} timed out"
            ) from err
        _, writer = reader_writer_pair
        try:
            _set_keepalive(writer.get_extra_info("socket"))
        except OSError as err:
            # The connection works without keepalive, but a dead gateway is not found.
            LOGGER.warning("Failed to turn on TCP keepalive: %s", err)
        return reader_writer_pair


def _set_keepalive(sock: socket.socket) -> None:
    """Turn on TCP keepalive and set its timing on the platforms that allow it."""
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    # macOS uses TCP_KEEPALIVE for the idle time.
    idle_option = getattr(socket, "TCP_KEEPIDLE", None) or getattr(
        socket, "TCP_KEEPALIVE", None
    )
    if idle_option is not None:
        sock.setsockopt(socket.IPPROTO_TCP, idle_option, KEEPALIVE_IDLE)
    if hasattr(socket, "TCP_KEEPINTVL"):
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, KEEPALIVE_INTERVAL)
    if hasattr(socket, "TCP_KEEPCNT"):
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT, KEEPALIVE_COUNT)
    # Keepalive probes are not sent while written data waits for an answer.
    # On Linux, this makes such a write fail after the same time.
    if hasattr(socket, "TCP_USER_TIMEOUT"):
        sock.setsockopt(
            socket.IPPROTO_TCP, socket.TCP_USER_TIMEOUT, KEEPALIVE_TIMEOUT * 1000
        )
