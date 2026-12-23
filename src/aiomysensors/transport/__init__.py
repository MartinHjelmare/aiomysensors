"""Provide a MySensors transport."""

from abc import ABC, abstractmethod
import asyncio

from aiomysensors.exceptions import (
    TransportError,
    TransportFailedError,
    TransportReadError,
)
from aiomysensors.model.message import Message

DELIMITER = ";"
TERMINATOR = b"\n"


def line_to_message(line: str) -> Message:
    """Convert a line of the MySensors serial protocol to a message.

    Raise InvalidMessageError if the line is not a message.
    """
    # Only remove the line end. The payload can have spaces and delimiters.
    return Message.from_fields(
        line.removesuffix("\n").removesuffix("\r").split(DELIMITER, 5)
    )


def message_to_line(message: Message) -> str:
    """Convert a message to a line of the MySensors serial protocol."""
    return (
        f"{message.node_id};{message.child_id};{message.command};"
        f"{message.ack};{message.message_type};{message.payload}\n"
    )


class Transport(ABC):
    """Represent a MySensors transport.

    Method callers should handle TransportError.
    TransportFailedError means that the transport can't be used anymore.
    The caller should disconnect and connect again.
    TransportReadError means that one message could not be read.
    InvalidMessageError means that the received data is not a message.
    The caller can read again after these two errors.
    """

    @abstractmethod
    async def connect(self) -> None:
        """Connect the transport."""

    @abstractmethod
    async def disconnect(self) -> None:
        """Disconnect the transport."""

    @abstractmethod
    async def read(self) -> Message:
        """Return a received message.

        Raise InvalidMessageError if the received data is not a message.
        """

    @abstractmethod
    async def write(self, message: Message) -> None:
        """Write a message to the transport."""


class StreamTransport(Transport):
    """Represent a stream transport."""

    def __init__(self) -> None:
        """Set up stream transport."""
        self.reader: asyncio.StreamReader | None = None
        self.writer: asyncio.StreamWriter | None = None

    @abstractmethod
    async def _open_connection(
        self,
    ) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        """Open the stream connection."""

    async def connect(self) -> None:
        """Connect the transport."""
        try:
            self.reader, self.writer = await self._open_connection()
        except OSError as err:
            raise TransportError(
                f"Failed to connect to stream transport: {err}",
            ) from err

    async def disconnect(self) -> None:
        """Disconnect the transport."""
        writer = self.writer
        self.reader = self.writer = None
        if writer is None:
            return
        try:
            writer.close()
            await writer.wait_closed()
        except OSError:
            pass

    async def read(self) -> Message:
        """Return a received message.

        A line over the stream limit is discarded up to the next terminator,
        then TransportReadError is raised.
        """
        # Disconnect clears self.reader, also while this method waits.
        reader = self.reader
        if reader is None:
            raise TransportError("Not connected to stream transport.")

        # The outer try also handles errors from discarding a line over the limit.
        try:
            try:
                read = await reader.readuntil(TERMINATOR)
            except asyncio.LimitOverrunError as err:
                await self._discard_line(reader, err.consumed)
                raise TransportReadError(err) from err
        except asyncio.IncompleteReadError as err:
            raise TransportFailedError(
                "Stream transport connection closed. "
                f"Partial bytes read: {err.partial!r}",
            ) from err
        except OSError as err:
            raise TransportFailedError(
                f"Failed reading from stream transport: {err}",
            ) from err

        try:
            line = read.decode()
        except UnicodeDecodeError as err:
            raise TransportReadError(err, read) from err

        return line_to_message(line)

    @staticmethod
    async def _discard_line(reader: asyncio.StreamReader, consumed: int) -> None:
        """Discard a line that is longer than the stream limit.

        Remove the bytes up to and including the next terminator from the buffer,
        so that the next read starts on the next line. This waits for the
        terminator. If the read is cancelled during the wait, the next read
        starts inside the long line.
        """
        while True:
            await reader.readexactly(consumed)
            try:
                await reader.readuntil(TERMINATOR)
            except asyncio.LimitOverrunError as err:
                consumed = err.consumed
            else:
                return

    async def write(self, message: Message) -> None:
        """Write a message to the transport."""
        if self.writer is None:
            raise TransportError("Not connected to stream transport.")

        try:
            self.writer.write(message_to_line(message).encode())
            await self.writer.drain()
        except OSError as err:
            raise TransportFailedError(
                f"Failed writing to stream transport: {err}",
            ) from err
