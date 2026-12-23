"""Test the tcp transport."""

import asyncio
from collections.abc import Generator
from unittest.mock import AsyncMock, call, patch

import pytest

from aiomysensors.exceptions import (
    TransportError,
    TransportFailedError,
)
from aiomysensors.model.message import Message
from aiomysensors.transport.tcp import TCPTransport


@pytest.fixture(name="tcp")
def tcp_fixture() -> Generator[AsyncMock]:
    """Mock the tcp connection."""
    mock_reader = AsyncMock(spec=asyncio.StreamReader)
    mock_writer = AsyncMock(spec=asyncio.StreamWriter)
    with patch("aiomysensors.transport.tcp.asyncio.open_connection") as open_tcp:
        open_tcp.return_value = (mock_reader, mock_writer)
        yield open_tcp


async def test_connect_disconnect(tcp: AsyncMock) -> None:
    """Test TCP transport connect and disconnect."""
    transport = TCPTransport("1.1.1.1", 9999)

    await transport.connect()

    assert tcp.call_count == 1
    assert tcp.call_args == call(host="1.1.1.1", port=9999, happy_eyeballs_delay=0.25)

    await transport.disconnect()

    _, mock_writer = tcp.return_value
    assert mock_writer.close.call_count == 1
    assert mock_writer.wait_closed.call_count == 1


async def test_connect_failure(tcp: AsyncMock) -> None:
    """Test TCP transport connect failure."""
    tcp.side_effect = OSError("Boom")
    transport = TCPTransport("1.1.1.1", 9999)

    with pytest.raises(TransportError):
        await transport.connect()


async def test_connect_timeout(tcp: AsyncMock, monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that a TCP connect without an answer times out."""
    monkeypatch.setattr("aiomysensors.transport.tcp.CONNECT_TIMEOUT", 0.01)

    async def wait_forever(**_kwargs: object) -> None:
        """Wait for an answer that never comes."""
        await asyncio.Event().wait()

    tcp.side_effect = wait_forever
    transport = TCPTransport("1.1.1.1", 9999)

    with pytest.raises(TransportError, match=r"1\.1\.1\.1:9999 timed out"):
        await transport.connect()


async def test_disconnect_failure(tcp: AsyncMock) -> None:
    """Test TCP transport disconnect failure."""
    _, mock_writer = tcp.return_value
    mock_writer.wait_closed.side_effect = OSError("Boom")
    transport = TCPTransport("1.1.1.1", 9999)

    await transport.connect()
    # Disconnect error should be caught.
    await transport.disconnect()

    assert tcp.call_count == 1
    assert tcp.call_args == call(host="1.1.1.1", port=9999, happy_eyeballs_delay=0.25)

    assert mock_writer.close.call_count == 1
    assert mock_writer.wait_closed.call_count == 1


async def test_read_write(tcp: AsyncMock) -> None:
    """Test TCP transport read and write."""
    mock_reader, mock_writer = tcp.return_value
    bytes_message = b"0;0;0;0;0;test\n"
    mock_reader.readuntil.return_value = bytes_message
    transport = TCPTransport("1.1.1.1", 9999)

    await transport.connect()

    assert tcp.call_count == 1
    assert tcp.call_args == call(host="1.1.1.1", port=9999, happy_eyeballs_delay=0.25)

    read = await transport.read()
    assert read == Message(payload="test")

    await transport.write(read)
    assert mock_writer.write.call_count == 1
    assert mock_writer.write.call_args == call(bytes_message)

    await transport.disconnect()

    assert mock_writer.close.call_count == 1
    assert mock_writer.wait_closed.call_count == 1


async def test_read_failure(tcp: AsyncMock) -> None:
    """Test TCP transport read failure."""
    mock_reader, mock_writer = tcp.return_value
    transport = TCPTransport("1.1.1.1", 9999)

    await transport.connect()

    assert tcp.call_count == 1
    assert tcp.call_args == call(host="1.1.1.1", port=9999, happy_eyeballs_delay=0.25)

    mock_reader.readuntil.side_effect = asyncio.IncompleteReadError(
        partial=b"partial_test",
        expected=20,
    )

    with pytest.raises(TransportFailedError, match="partial_test"):
        await transport.read()

    mock_reader.readuntil.side_effect = OSError("Boom")

    with pytest.raises(TransportFailedError):
        await transport.read()

    await transport.disconnect()

    assert mock_writer.close.call_count == 1
    assert mock_writer.wait_closed.call_count == 1


async def test_write_failure(tcp: AsyncMock) -> None:
    """Test TCP transport write failure."""
    mock_reader, mock_writer = tcp.return_value
    bytes_message = b"0;0;0;0;0;test\n"
    mock_reader.readuntil.return_value = bytes_message
    transport = TCPTransport("1.1.1.1", 9999)

    await transport.connect()

    assert tcp.call_count == 1
    assert tcp.call_args == call(host="1.1.1.1", port=9999, happy_eyeballs_delay=0.25)

    read = await transport.read()

    mock_writer.write.side_effect = OSError("Boom")

    with pytest.raises(TransportFailedError):
        await transport.write(read)

    await transport.disconnect()

    assert mock_writer.close.call_count == 1
    assert mock_writer.wait_closed.call_count == 1
