"""Test the gateway."""

import asyncio
from pathlib import Path
from unittest.mock import patch

import pytest

from aiomysensors import persistence
from aiomysensors.exceptions import InvalidMessageError, TransportError
from aiomysensors.gateway import Config, Gateway
from aiomysensors.model.message import Message, MessageSchema
from aiomysensors.model.node import Node
from aiomysensors.model.protocol import PROTOCOL_VERSIONS
from tests.common import MockTransport, read_saved_ids, wait_for_saved_ids


@pytest.mark.usefixtures("node", "child")
@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
async def test_listen(
    gateway: Gateway,
    message: Message,
    message_schema: MessageSchema,
) -> None:
    """Test gateway listen."""
    cmd = message.to_string(message_schema)

    async with gateway:
        msg = await anext(gateway.listen())

    assert msg.to_string(message_schema) == cmd


async def test_listen_invalid_message(
    gateway: Gateway, transport: MockTransport
) -> None:
    """Test gateway listen for invalid message."""
    transport.messages.append("invalid")

    async with gateway:
        with pytest.raises(InvalidMessageError):
            await anext(gateway.listen())


@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
async def test_send(
    gateway: Gateway,
    message: Message,
    message_schema: MessageSchema,
    transport: MockTransport,
) -> None:
    """Test gateway send."""
    cmd = message.to_string(message_schema)

    async with gateway:
        await gateway.send(message)

    assert transport.writes == [cmd]


@pytest.mark.usefixtures("child")
@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
async def test_unset_protocol_version(
    message: Message,
    message_schema: MessageSchema,
    node: Node,
    transport: MockTransport,
) -> None:
    """Test gateway listen."""
    gateway = Gateway(transport)
    gateway.nodes[0] = node
    cmd = message.to_string(message_schema)

    async with gateway:
        msg = await anext(gateway.listen())

    assert msg.to_string(message_schema) == cmd
    assert transport.writes == [Message(0, 255, 3, 0, 2, "").to_string(message_schema)]


async def test_persistence(
    persistence_data: str, tmp_path: Path, transport: MockTransport
) -> None:
    """Test that the gateway loads nodes and saves a removed node on exit."""
    path = tmp_path / "persistence.json"
    await asyncio.to_thread(path.write_text, persistence_data)
    gateway = Gateway(transport, Config(persistence_file=str(path)))

    assert not gateway.nodes

    async with gateway:
        assert gateway.nodes[1].children[1].values[49] == "40.741894,-73.989311,12"
        gateway.nodes.pop(1)

    assert "1" not in await read_saved_ids(path)


async def test_persistence_scheduled_save(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, transport: MockTransport
) -> None:
    """Test that a node that presents is saved while the gateway is connected."""
    monkeypatch.setattr(persistence, "SAVE_INTERVAL", 0.01)
    path = tmp_path / "persistence.json"
    transport.messages.append("1;255;0;0;17;2.0\n")
    gateway = Gateway(transport, Config(persistence_file=str(path)))

    async with gateway:
        await anext(gateway.listen())

        await wait_for_saved_ids(path, {"1"})


async def test_connect_error(tmp_path: Path, transport: MockTransport) -> None:
    """Test that a failed connect leaves no task."""
    path = tmp_path / "persistence.json"
    gateway = Gateway(transport, Config(persistence_file=str(path)))
    tasks = asyncio.all_tasks()

    with (
        patch.object(transport, "connect", side_effect=TransportError("Boom")),
        pytest.raises(TransportError),
    ):
        await gateway.__aenter__()

    assert asyncio.all_tasks() == tasks


async def test_disconnect_error(
    node: Node, tmp_path: Path, transport: MockTransport
) -> None:
    """Test that nodes are saved when the disconnect fails."""
    path = tmp_path / "persistence.json"
    gateway = Gateway(transport, Config(persistence_file=str(path)))
    await gateway.__aenter__()
    gateway.nodes[node.node_id] = node

    with (
        patch.object(transport, "disconnect", side_effect=TransportError("Boom")),
        pytest.raises(TransportError),
    ):
        await gateway.__aexit__(None, None, None)

    assert await read_saved_ids(path) == {"0"}
