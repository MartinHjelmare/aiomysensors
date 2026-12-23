"""Test the stream transport with a real stream reader."""

import asyncio
from unittest.mock import AsyncMock

import pytest

from aiomysensors.exceptions import (
    InvalidMessageError,
    TransportError,
    TransportFailedError,
    TransportReadError,
)
from aiomysensors.model.const import Command, SetReq
from aiomysensors.model.message import Message
from aiomysensors.transport import StreamTransport, line_to_message, message_to_line

LIMIT = 16


class MockStreamTransport(StreamTransport):
    """Represent a stream transport with a real stream reader."""

    def __init__(self) -> None:
        """Set up the transport."""
        super().__init__()
        self.stream_reader = asyncio.StreamReader(limit=LIMIT)

    async def _open_connection(
        self,
    ) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        """Open the stream connection."""
        return self.stream_reader, AsyncMock(spec=asyncio.StreamWriter)


@pytest.fixture(name="transport")
async def transport_fixture() -> MockStreamTransport:
    """Return a connected stream transport."""
    transport = MockStreamTransport()
    await transport.connect()
    return transport


@pytest.mark.parametrize(
    ("line", "payload"),
    [
        ("1;2;1;0;47;57\n", "57"),
        ("1;2;1;0;47;\n", ""),
        ("1;2;1;0;47;a;b;c\n", "a;b;c"),
        ("1;2;1;0;47;a;b;c", "a;b;c"),
        ("1;2;1;0;47;text with end space \n", "text with end space "),
        ("1;2;1;0;47; \r\n", " "),
        ("1;2;1;0;47;;\n", ";"),
    ],
)
def test_line_to_message(line: str, payload: str) -> None:
    """Test that a line is converted and that the payload is kept as it is."""
    assert line_to_message(line) == Message(1, 2, 1, 0, 47, payload)


@pytest.mark.parametrize(
    ("message", "line"),
    [
        (Message(), "0;0;0;0;0;\n"),
        (Message(1, 255, 3, 1, 0, "57"), "1;255;3;1;0;57\n"),
        (Message(1, 2, 1, 0, 47, "a;b "), "1;2;1;0;47;a;b \n"),
        (Message(1, 2, Command.set, 0, SetReq.V_TEXT, "a"), "1;2;1;0;47;a\n"),
    ],
)
def test_message_to_line(message: Message, line: str) -> None:
    """Test that a message is converted to a line, and back to the same message."""
    assert message_to_line(message) == line
    assert line_to_message(line) == message


async def test_read_not_a_message(transport: MockStreamTransport) -> None:
    """Test reading lines that are not a message."""
    transport.stream_reader.feed_data(b"0;0;3\nx;0;3;0;14;a\n0;0;3;0;14;a\n")

    with pytest.raises(InvalidMessageError):
        await transport.read()

    with pytest.raises(InvalidMessageError):
        await transport.read()

    assert await transport.read() == Message(0, 0, 3, 0, 14, "a")


async def test_read_lines(transport: MockStreamTransport) -> None:
    """Test reading lines."""
    transport.stream_reader.feed_data(b"0;0;3;0;14;a\n1;1;1;0;47;b\n")

    assert await transport.read() == Message(0, 0, 3, 0, 14, "a")
    assert await transport.read() == Message(1, 1, 1, 0, 47, "b")


async def test_read_not_utf8(transport: MockStreamTransport) -> None:
    """Test reading bytes that are not UTF-8."""
    transport.stream_reader.feed_data(b"\xff\xfe\n0;0;3;0;14;a\n")

    with pytest.raises(TransportReadError) as exc_info:
        await transport.read()

    assert exc_info.value.partial_bytes == b"\xff\xfe\n"
    assert await transport.read() == Message(0, 0, 3, 0, 14, "a")


async def test_read_line_over_limit(transport: MockStreamTransport) -> None:
    """Test reading a line that is longer than the stream limit."""
    transport.stream_reader.feed_data(b"x" * (LIMIT * 2) + b"\n0;0;3;0;14;a\n")

    with pytest.raises(TransportReadError):
        await transport.read()

    assert await transport.read() == Message(0, 0, 3, 0, 14, "a")


async def test_read_two_lines_over_limit(transport: MockStreamTransport) -> None:
    """Test reading two lines in a row that are longer than the stream limit."""
    transport.stream_reader.feed_data(
        b"x" * (LIMIT * 2) + b"\n" + b"y" * (LIMIT * 2) + b"\n0;0;3;0;14;a\n"
    )

    with pytest.raises(TransportReadError):
        await transport.read()

    with pytest.raises(TransportReadError):
        await transport.read()

    assert await transport.read() == Message(0, 0, 3, 0, 14, "a")


async def test_read_line_over_limit_in_parts(
    transport: MockStreamTransport,
) -> None:
    """Test reading a line over the stream limit that arrives in parts."""
    reader = transport.stream_reader
    reader.feed_data(b"x" * (LIMIT + 1))
    read_task = asyncio.create_task(transport.read())
    await asyncio.sleep(0)

    for _ in range(3):
        reader.feed_data(b"y" * LIMIT)
        await asyncio.sleep(0)

    assert not read_task.done()

    reader.feed_data(b"end\n0;0;3;0;14;a\n")

    with pytest.raises(TransportReadError):
        await read_task

    assert await transport.read() == Message(0, 0, 3, 0, 14, "a")


async def test_read_end_of_stream(transport: MockStreamTransport) -> None:
    """Test reading when the connection is closed."""
    transport.stream_reader.feed_data(b"0;0;3")
    transport.stream_reader.feed_eof()

    with pytest.raises(TransportFailedError, match="0;0;3"):
        await transport.read()

    # The error stays the same on the next read.
    with pytest.raises(TransportFailedError):
        await transport.read()


async def test_read_end_of_stream_in_line_over_limit(
    transport: MockStreamTransport,
) -> None:
    """Test end of stream while a line over the stream limit is discarded."""
    transport.stream_reader.feed_data(b"x" * (LIMIT * 2))
    transport.stream_reader.feed_eof()

    with pytest.raises(TransportFailedError):
        await transport.read()


async def test_read_os_error_in_line_over_limit(
    transport: MockStreamTransport,
) -> None:
    """Test an OS error while a line over the stream limit is discarded."""
    transport.stream_reader.feed_data(b"x" * (LIMIT * 2))
    read_task = asyncio.create_task(transport.read())
    await asyncio.sleep(0)

    transport.stream_reader.set_exception(OSError("Boom"))

    with pytest.raises(TransportFailedError, match="Boom"):
        await read_task


@pytest.mark.parametrize("error", [None, OSError("Boom")])
async def test_not_connected_after_disconnect(
    transport: MockStreamTransport, error: OSError | None
) -> None:
    """Test that read and write fail after disconnect, until the next connect."""
    writer = transport.writer
    assert isinstance(writer, AsyncMock)
    writer.wait_closed.side_effect = error

    await transport.disconnect()

    with pytest.raises(TransportError, match="Not connected"):
        await transport.read()
    with pytest.raises(TransportError, match="Not connected"):
        await transport.write(Message())

    # Disconnect again does nothing.
    await transport.disconnect()
    assert writer.close.call_count == 1

    await transport.connect()
    transport.stream_reader.feed_data(b"1;2;1;0;47;57\n")

    assert await transport.read() == Message(1, 2, 1, 0, 47, "57")
