"""Test the gateway."""

import asyncio
from pathlib import Path
from unittest.mock import patch

import pytest

from aiomysensors import persistence
from aiomysensors.exceptions import (
    InvalidMessageError,
    MissingChildError,
    MissingNodeError,
    TransportError,
)
from aiomysensors.gateway import Config, Gateway
from aiomysensors.model.message import Message, MessageSchema
from aiomysensors.model.node import Child, Node
from aiomysensors.model.protocol import PROTOCOL_VERSIONS
from tests.common import MockTransport, read_saved_ids, wait_for_saved_ids

# The protocol version and the message that a sleeping node sends when it wakes up.
WAKE_UP_MESSAGES = [
    ("2.0", "0;255;3;0;22;1\n"),
    ("2.1", "0;255;3;0;22;1\n"),
    ("2.2", "0;255;3;0;32;500\n"),
]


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


@pytest.mark.usefixtures("node")
@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
@pytest.mark.parametrize(
    ("message_to_send", "write"),
    [
        (Message(0, 255, 0, 0, 17, "2.0"), "0;255;0;0;17;2.0\n"),  # presentation
        (Message(0, 0, 2, 0, 0), "0;0;2;0;0;\n"),  # req
        (Message(0, 255, 3, 0, 13), "0;255;3;0;13;\n"),  # internal, reboot
        (Message(0, 255, 4, 0, 0), "0;255;4;0;0;\n"),  # stream
    ],
)
async def test_send_not_set_message(
    gateway: Gateway,
    message_to_send: Message,
    transport: MockTransport,
    write: str,
) -> None:
    """Test sending messages that are not set messages."""
    await gateway.send(message_to_send)

    assert transport.writes == [write]


async def test_send_missing_node(gateway: Gateway, transport: MockTransport) -> None:
    """Test sending a set message to a node that is not known."""
    await gateway.send(Message(1, 0, 1, 0, 0, "20.0"))

    assert transport.writes == ["1;0;1;0;0;20.0\n"]


@pytest.mark.usefixtures("child")
@pytest.mark.parametrize(
    ("message_schema", "wake_up"), WAKE_UP_MESSAGES, indirect=["message_schema"]
)
async def test_send_sleeping_node(
    gateway: Gateway, node: Node, transport: MockTransport, wake_up: str
) -> None:
    """Test that the last set message is written when the node wakes up."""
    node.sleeping = True

    await gateway.send(Message(0, 0, 1, 0, 0, "20.0"))
    await gateway.send(Message(0, 0, 1, 0, 0, "21.0"))

    assert not transport.writes

    transport.messages.extend([wake_up, wake_up])
    await anext(gateway.listen())

    assert transport.writes == ["0;0;1;0;0;21.0\n"]

    await anext(gateway.listen())

    assert transport.writes == ["0;0;1;0;0;21.0\n"]


@pytest.mark.parametrize(
    ("message_schema", "wake_up"), WAKE_UP_MESSAGES, indirect=["message_schema"]
)
async def test_send_sleeping_node_all_commands(
    gateway: Gateway, node: Node, transport: MockTransport, wake_up: str
) -> None:
    """Test that all messages wait until the node wakes up."""
    node.sleeping = True

    # The set and the req message have the same child id and message type.
    await gateway.send(Message(0, 0, 1, 0, 0, "20.0"))
    await gateway.send(Message(0, 0, 2, 0, 0))
    await gateway.send(Message(0, 255, 3, 0, 13))  # I_REBOOT
    await gateway.send(Message(0, 255, 3, 0, 19))  # I_PRESENTATION

    assert not transport.writes

    transport.messages.extend([wake_up, wake_up])
    await anext(gateway.listen())

    writes = [
        "0;0;1;0;0;20.0\n",
        "0;0;2;0;0;\n",
        "0;255;3;0;13;\n",
        "0;255;3;0;19;\n",
    ]
    assert transport.writes == writes

    await anext(gateway.listen())

    assert transport.writes == writes


@pytest.mark.usefixtures("child")
@pytest.mark.parametrize(
    ("message_schema", "wake_up"), WAKE_UP_MESSAGES, indirect=["message_schema"]
)
async def test_send_during_wake_up(
    gateway: Gateway, node: Node, transport: MockTransport, wake_up: str
) -> None:
    """Test that a message sent while the node wakes up is not lost."""
    node.sleeping = True
    node.add_child(1, 6)
    await gateway.send(Message(0, 0, 1, 0, 0, "20.0"))
    await gateway.send(Message(0, 1, 1, 0, 0, "20.0"))
    transport.messages.extend([wake_up, wake_up])
    write = transport.write

    async def write_and_send(decoded_message: str) -> None:
        """Send new values while the first old value is written."""
        await write(decoded_message)
        if len(transport.writes) == 1:
            await gateway.send(Message(0, 0, 1, 0, 0, "21.0"))
            await gateway.send(Message(0, 1, 1, 0, 0, "21.0"))

    with patch.object(transport, "write", side_effect=write_and_send):
        await anext(gateway.listen())

    assert transport.writes == ["0;0;1;0;0;20.0\n", "0;1;1;0;0;21.0\n"]
    transport.writes.clear()

    await anext(gateway.listen())

    assert transport.writes == ["0;0;1;0;0;21.0\n"]


@pytest.mark.usefixtures("child")
@pytest.mark.parametrize(
    ("message_schema", "wake_up"), WAKE_UP_MESSAGES, indirect=["message_schema"]
)
async def test_send_after_restart(
    gateway: Gateway, node: Node, transport: MockTransport, wake_up: str
) -> None:
    """Test that an old value is not written after a newer value."""
    node.sleeping = True
    await gateway.send(Message(0, 0, 1, 0, 0, "20.0"))
    await gateway.send(Message(0, 1, 1, 0, 0, "20.0"))

    # The node restarts and is awake.
    presentation = f"0;255;0;0;17;{gateway.protocol_version}\n"
    transport.messages.extend([presentation, wake_up])
    await anext(gateway.listen())
    await gateway.send(Message(0, 0, 1, 0, 0, "21.0"))

    assert transport.writes == ["0;0;1;0;0;21.0\n"]
    transport.writes.clear()

    await anext(gateway.listen())

    # Only the value of the other child was still waiting.
    assert transport.writes == ["0;1;1;0;0;20.0\n"]


@pytest.mark.usefixtures("child")
@pytest.mark.parametrize("sleeping", [False, True])
@pytest.mark.parametrize(
    ("message_schema", "wake_up"), WAKE_UP_MESSAGES, indirect=["message_schema"]
)
async def test_send_invalid_message(
    gateway: Gateway,
    node: Node,
    sleeping: bool,
    transport: MockTransport,
    wake_up: str,
) -> None:
    """Test that an invalid message is refused and not kept for a sleeping node."""
    node.sleeping = sleeping

    with pytest.raises(InvalidMessageError):
        await gateway.send(Message(0, 0, 1, 0, 999, "20.0"))

    transport.messages.append(wake_up)
    await anext(gateway.listen())

    assert not transport.writes


@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
@pytest.mark.parametrize(
    ("ack", "write"),
    [(False, "0;0;1;0;0;21.0\n"), (True, "0;0;1;1;0;21.0\n")],
)
async def test_set_child_value(
    ack: bool,
    child: Child,
    gateway: Gateway,
    transport: MockTransport,
    write: str,
) -> None:
    """Test that a value is sent and that the stored value does not change."""
    await gateway.set_child_value(0, 0, 0, "21.0", ack=ack)

    assert transport.writes == [write]
    assert child.values == {0: "20.0"}


async def test_set_child_value_ack(
    child: Child, gateway: Gateway, transport: MockTransport
) -> None:
    """Test that the stored value changes when the node sends the message back."""
    await gateway.set_child_value(0, 0, 0, "21.0", ack=True)
    transport.messages.append(transport.writes[0])

    await anext(gateway.listen())

    assert child.values == {0: "21.0"}


@pytest.mark.parametrize(
    ("message_schema", "wake_up"), WAKE_UP_MESSAGES, indirect=["message_schema"]
)
async def test_set_child_value_sleeping_node(
    child: Child, gateway: Gateway, node: Node, transport: MockTransport, wake_up: str
) -> None:
    """Test that a value for a sleeping node is sent when the node wakes up."""
    node.sleeping = True

    await gateway.set_child_value(0, 0, 0, "21.0")

    assert not transport.writes

    transport.messages.append(wake_up)
    await anext(gateway.listen())

    assert transport.writes == ["0;0;1;0;0;21.0\n"]
    assert child.values == {0: "20.0"}


@pytest.mark.usefixtures("child")
@pytest.mark.parametrize(
    ("node_id", "child_id", "value_type", "error", "error_text"),
    [
        (1, 0, 0, MissingNodeError, "Node 1 not found"),
        (0, 1, 0, MissingChildError, "Child 1 on node 0 not found"),
        # V_HUM on S_TEMP.
        (0, 0, 1, InvalidMessageError, "Invalid message type 1 for child type 6"),
        # Not a value type in the protocol.
        (0, 0, 999, InvalidMessageError, "Invalid message type 999 for child type 6"),
    ],
)
async def test_set_child_value_error(
    child_id: int,
    error: type[Exception],
    error_text: str,
    gateway: Gateway,
    node_id: int,
    transport: MockTransport,
    value_type: int,
) -> None:
    """Test that a value that the child can't have is not sent."""
    with pytest.raises(error, match=error_text):
        await gateway.set_child_value(node_id, child_id, value_type, "21.0")

    assert not transport.writes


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
