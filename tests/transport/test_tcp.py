"""Test the tcp transport."""

import asyncio
from collections.abc import Generator
import errno
import socket
import sys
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


async def test_keepalive() -> None:
    """Test that TCP keepalive is on for a real connection."""
    server_writers: list[asyncio.StreamWriter] = []

    def handle_client(
        _reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        server_writers.append(writer)

    server = await asyncio.start_server(handle_client, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    transport = TCPTransport("127.0.0.1", port)

    async with server:
        await transport.connect()
        assert transport.writer
        sock = transport.writer.get_extra_info("socket")

        assert sock.getsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE) != 0
        if sys.platform == "linux":
            assert sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE) == 60
            assert sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL) == 10
            assert sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT) == 3
            assert sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_USER_TIMEOUT) == 90000

        await transport.disconnect()
        for writer in server_writers:
            writer.close()
            await writer.wait_closed()


async def test_keepalive_failure(
    tcp: AsyncMock, caplog: pytest.LogCaptureFixture
) -> None:
    """Test that a failure to set keepalive is logged and the connection is kept."""
    _, mock_writer = tcp.return_value
    mock_writer.get_extra_info.return_value.setsockopt.side_effect = OSError("Boom")
    transport = TCPTransport("1.1.1.1", 9999)

    await transport.connect()

    assert "Failed to turn on TCP keepalive: Boom" in caplog.text
    assert transport.writer is mock_writer
    assert mock_writer.close.call_count == 0


async def test_keepalive_timeout(tcp: AsyncMock) -> None:
    """Test that a keepalive timeout on read raises TransportFailedError."""
    mock_reader, _ = tcp.return_value
    mock_reader.readuntil.side_effect = TimeoutError(
        errno.ETIMEDOUT, "Connection timed out"
    )
    transport = TCPTransport("1.1.1.1", 9999)
    await transport.connect()

    with pytest.raises(TransportFailedError, match="Connection timed out"):
        await transport.read()


@pytest.mark.parametrize(
    ("missing_options", "extra_options", "expected_calls"),
    [
        (
            ["TCP_KEEPIDLE", "TCP_USER_TIMEOUT"],
            {"TCP_KEEPALIVE": 0x10},
            [
                call(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1),
                call(socket.IPPROTO_TCP, 0x10, 60),
                call(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, 10),
                call(socket.IPPROTO_TCP, socket.TCP_KEEPCNT, 3),
            ],
        ),
        (
            [
                "TCP_KEEPIDLE",
                "TCP_KEEPALIVE",
                "TCP_KEEPINTVL",
                "TCP_KEEPCNT",
                "TCP_USER_TIMEOUT",
            ],
            {},
            [call(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)],
        ),
    ],
    ids=["macos", "no_timing_options"],
)
async def test_keepalive_platform_options(
    tcp: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
    missing_options: list[str],
    extra_options: dict[str, int],
    expected_calls: list,
) -> None:
    """Test that only the keepalive options of the platform are set."""
    for name in missing_options:
        monkeypatch.delattr(socket, name, raising=False)
    for name, value in extra_options.items():
        monkeypatch.setattr(socket, name, value, raising=False)
    _, mock_writer = tcp.return_value
    transport = TCPTransport("1.1.1.1", 9999)

    await transport.connect()

    setsockopt = mock_writer.get_extra_info.return_value.setsockopt
    assert setsockopt.call_args_list == expected_calls
