"""Provide a TCP transport."""

import asyncio

from . import StreamTransport

CONNECT_TIMEOUT = 10  # seconds
HAPPY_EYEBALLS_DELAY = 0.25  # seconds


class TCPTransport(StreamTransport):
    """Represent a TCP transport."""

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
        return reader_writer_pair
