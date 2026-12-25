"""Test the gateway."""

import asyncio
import logging
from pathlib import Path
from unittest.mock import patch

import pytest

from aiomysensors import persistence
from aiomysensors.exceptions import (
    InvalidMessageError,
    MissingChildError,
    MissingNodeError,
    TransportError,
    TransportFailedError,
    TransportReadError,
)
from aiomysensors.gateway import Config, Gateway
from aiomysensors.model.const import (
    STRICT_SYSTEM_COMMAND_TYPES,
    Command,
    Presentation,
    SetReq,
    Stream,
)
from aiomysensors.model.message import Message, MessageSchema
from aiomysensors.model.node import Child, Node
from aiomysensors.model.protocol import PROTOCOL_VERSIONS
from aiomysensors.transport import message_to_line
from tests.common import (
    LogsMessageError,
    MockTransport,
    read_saved_ids,
    wait_for_saved_ids,
)

# The protocol version and the message that a sleeping node sends when it wakes up.
WAKE_UP_MESSAGES = [
    ("2.0", "0;255;3;0;22;1\n"),
    ("2.1", "0;255;3;0;22;1\n"),
    ("2.2", "0;255;3;0;32;500\n"),
    ("2.3", "0;255;3;0;32;500\n"),
]


@pytest.mark.usefixtures("node", "child")
@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
async def test_listen(
    gateway: Gateway,
    message: Message,
) -> None:
    """Test gateway listen."""
    cmd = message_to_line(message)

    async with gateway:
        msg = await anext(gateway.listen())

    assert message_to_line(msg) == cmd


@pytest.mark.parametrize(
    ("message_schema", "child_type", "value_type"),
    [
        ("1.4", Presentation.S_IR, SetReq.V_IR_SEND),
        ("1.4", Presentation.S_TEMP, SetReq.V_CURRENT),
        ("1.4", Presentation.S_COVER, SetReq.V_STATUS),
        ("1.5", Presentation.S_RGB_LIGHT, SetReq.V_STATUS),
        ("1.5", Presentation.S_RGBW_LIGHT, SetReq.V_STATUS),
        ("2.0", Presentation.S_TEMP, SetReq.V_IR_RECORD),
    ],
    indirect=["message_schema"],
)
async def test_listen_any_value_type_of_version(
    gateway: Gateway,
    node: Node,
    transport: MockTransport,
    child_type: int,
    value_type: int,
) -> None:
    """Test that a child stores each value type of the protocol version."""
    node.add_child(1, child_type)
    transport.messages.append(f"0;1;1;0;{int(value_type)};1\n")

    message = await anext(gateway.listen())

    assert message.message_type == value_type
    assert node.children[1].values == {value_type: "1"}


@pytest.mark.parametrize(
    ("message_schema", "child_type", "value_type"),
    [
        ("1.4", Presentation.S_TEMP, SetReq.V_UNIT_PREFIX),
        ("1.5", Presentation.S_IR, SetReq.V_IR_RECORD),
    ],
    indirect=["message_schema"],
)
async def test_listen_value_type_not_in_version(
    gateway: Gateway,
    node: Node,
    transport: MockTransport,
    child_type: int,
    value_type: int,
) -> None:
    """Test that a value type that is not in the protocol version is not stored."""
    node.add_child(1, child_type)
    transport.messages.append(f"0;1;1;0;{int(value_type)};1\n")

    with LogsMessageError(InvalidMessageError, match="message type"):
        await anext(gateway.listen())

    assert node.children[1].values == {}


@pytest.mark.usefixtures("node", "child")
@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
async def test_listen_message_errors(
    caplog: pytest.LogCaptureFixture,
    gateway: Gateway,
    transport: MockTransport,
) -> None:
    """Test that listen logs a message error and reads the next message."""
    caplog.set_level(logging.DEBUG)
    good_message = Message(0, 0, 1, 0, 0, "25.0")
    transport.messages.extend(
        [
            "x;0;1;0;0;25.0\n",  # not a message
            "0;0;1;0;999;25.0\n",  # invalid message type
            "0;0;1;0;0;25.0\r1\n",  # line break in the payload
            "1;0;1;0;0;25.0\n",  # missing node
            "0;1;1;0;0;25.0\n",  # missing child
            message_to_line(good_message),
        ]
    )
    read = transport.read
    read_error = TransportReadError(UnicodeDecodeError("utf-8", b"\xff", 0, 1, "bad"))
    calls = 0

    async def read_with_error() -> Message:
        """Raise a read error on the first read."""
        nonlocal calls
        calls += 1
        if calls == 1:
            raise read_error
        return await read()

    with patch.object(transport, "read", side_effect=read_with_error):
        message = await anext(gateway.listen())

    assert message == good_message
    assert gateway.nodes[0].children[0].values[0] == "25.0"
    protocol = gateway.protocol
    records = [
        (level, text)
        for name, level, text in caplog.record_tuples
        if name == "aiomysensors"
    ]
    assert records == [
        (logging.WARNING, str(read_error)),
        (
            logging.WARNING,
            (
                "Failed to parse fields ['x', '0', '1', '0', '0', '25.0'] to message: "
                "invalid literal for int() with base 10: 'x'"
            ),
        ),
        (
            logging.WARNING,
            (
                f"Skipped {Message(0, 0, 1, 0, 999, '25.0')}: "
                f"The message type must one of {set(protocol.get_message_types(1))} "
                "when command is 1, got 999."
            ),
        ),
        (
            logging.WARNING,
            (
                f"Skipped {Message(0, 0, 1, 0, 0, '25.0\r1')}: "
                "The payload must not have a line break, got '25.0\\r1'."
            ),
        ),
        (
            logging.DEBUG,
            f"Skipped {Message(1, 0, 1, 0, 0, '25.0')}: Node 1 not found.",
        ),
        (
            logging.DEBUG,
            f"Skipped {Message(0, 1, 1, 0, 0, '25.0')}: Child 1 on node 0 not found.",
        ),
    ]


@pytest.mark.parametrize("message_schema", ["2.0"], indirect=True)
async def test_req_payload_is_kept(
    gateway: Gateway, node: Node, transport: MockTransport
) -> None:
    """Test that a req message is answered with the value that was received."""
    node.add_child(1, Presentation.S_INFO)
    transport.messages.extend(["0;1;1;0;47;a;b \n", "0;1;2;0;47;\n"])
    listener = gateway.listen()

    await anext(listener)
    await anext(listener)

    assert transport.writes == ["0;1;1;0;47;a;b \n"]


async def test_req_invalid_stored_value(
    child: Child, gateway: Gateway, transport: MockTransport
) -> None:
    """Test that a stored value with a line break is not written."""
    child.values[0] = "20.0\n0;0;1;0;0;21.0"
    transport.messages.append("0;0;2;0;0;\n")

    with LogsMessageError(InvalidMessageError, match="line break"):
        await anext(gateway.listen())

    assert not transport.writes


async def test_listen_too_many_nodes(
    caplog: pytest.LogCaptureFixture, gateway: Gateway, transport: MockTransport
) -> None:
    """Test that listen logs a warning when no node id is free."""
    for node_id in range(255):
        gateway.nodes[node_id] = Node(
            node_id=node_id, node_type=17, protocol_version="2.0"
        )
    transport.messages.append("255;255;3;0;3;\n")

    with pytest.raises(TransportFailedError, match="No message left"):
        await anext(gateway.listen())

    assert caplog.record_tuples == [
        (
            "aiomysensors",
            logging.WARNING,
            f"Skipped {Message(255, 255, 3, 0, 3)}: All 254 node ids are in use.",
        )
    ]


async def test_listen_transport_failed(
    gateway: Gateway, transport: MockTransport
) -> None:
    """Test that listen ends when the transport fails."""
    transport.messages.append("0;0;1;0;0;25.0\n")

    with (
        patch.object(transport, "read", side_effect=TransportFailedError("Boom")),
        pytest.raises(TransportFailedError, match="Boom"),
    ):
        await anext(gateway.listen())

    assert transport.messages == ["0;0;1;0;0;25.0\n"]


async def test_listen_write_error(gateway: Gateway, transport: MockTransport) -> None:
    """Test that listen ends when the answer to a message can't be written."""
    transport.messages.extend(["255;255;3;0;3;\n", "0;0;1;0;0;25.0\n"])

    with (
        patch.object(transport, "write", side_effect=TransportError("Boom")),
        pytest.raises(TransportError, match="Boom"),
    ):
        await anext(gateway.listen())

    assert transport.messages == ["0;0;1;0;0;25.0\n"]


async def test_listen_message_error_unset_protocol_version(
    transport: MockTransport,
) -> None:
    """Test that the version is requested after a message error."""
    gateway = Gateway(transport)
    gateway.nodes[0] = Node(node_id=0, node_type=17, protocol_version="2.0")
    transport.messages.append("0;255;3;0;0;abc\n")  # Invalid battery level

    with LogsMessageError(InvalidMessageError):
        await anext(gateway.listen())

    assert transport.writes == ["0;255;3;0;2;\n"]


async def test_listen_write_error_unset_protocol_version(
    transport: MockTransport,
) -> None:
    """Test that a failed answer is not followed by a version request."""
    gateway = Gateway(transport)
    transport.messages.append("0;255;3;0;6;\n")

    with (
        patch.object(
            transport, "write", side_effect=TransportFailedError("Boom")
        ) as write,
        pytest.raises(TransportFailedError, match="Boom"),
    ):
        await anext(gateway.listen())

    # Only the config answer, no version request.
    write.assert_awaited_once_with(Message(0, 255, 3, 0, 6, "M"))


async def test_listen_cancel_unset_protocol_version(transport: MockTransport) -> None:
    """Test that one cancel ends listen during a blocked answer."""
    gateway = Gateway(transport)
    transport.messages.append("0;255;3;0;6;\n")
    write_started = asyncio.Event()

    async def blocked_write(message: Message) -> None:
        transport.writes.append(message_to_line(message))
        write_started.set()
        await asyncio.Event().wait()

    with patch.object(transport, "write", side_effect=blocked_write):
        task = asyncio.create_task(anext(gateway.listen()))
        await write_started.wait()
        task.cancel()
        await asyncio.wait([task], timeout=1)
        done = task.done()
        # Clean up if the first cancel did not end listen.
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    assert done
    # Only the config answer, no version request.
    assert transport.writes == ["0;255;3;0;6;M\n"]


@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
async def test_send(
    gateway: Gateway,
    message: Message,
    transport: MockTransport,
) -> None:
    """Test gateway send."""
    cmd = message_to_line(message)

    async with gateway:
        transport.writes.clear()  # The version request on connect.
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


@pytest.mark.usefixtures("node")
@pytest.mark.parametrize("message_schema", ["2.3"], indirect=True)
@pytest.mark.parametrize(
    "message_type", [Stream.ST_FIRMWARE_CONFIRM, Stream.ST_FIRMWARE_RESPONSE_RLE]
)
async def test_firmware_stream_messages(
    gateway: Gateway, message_type: int, transport: MockTransport
) -> None:
    """Test listen and send of the stream messages that are new in version 2.3."""
    message = Message(0, 255, Command.stream, 0, message_type, "0A0B")
    line = f"0;255;4;0;{int(message_type)};0A0B\n"
    transport.messages.append(line)

    assert await anext(gateway.listen()) == message

    await gateway.send(message)

    assert transport.writes == [line]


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
    await gateway.send(Message(0, 0, 2, 0, 0))
    await gateway.send(Message(0, 255, 3, 0, 13))  # I_REBOOT
    await gateway.send(Message(0, 0, 1, 0, 0, "20.0"))
    await gateway.send(Message(0, 255, 3, 0, 19))  # I_PRESENTATION

    assert not transport.writes

    transport.messages.extend([wake_up, wake_up])
    await anext(gateway.listen())

    writes = [
        "0;0;2;0;0;\n",
        "0;0;1;0;0;20.0\n",
        "0;255;3;0;19;\n",
        "0;255;3;0;13;\n",  # The node does not read a message after the restart.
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

    async def write_and_send(message: Message) -> None:
        """Send new values while the first old value is written."""
        await write(message)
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
@pytest.mark.parametrize(
    "message_to_send",
    [
        Message(0, 0, 1, 0, 999, "20.0"),
        Message(0, 0, 1, 0, 0, "20.0\n0;0;1;0;0;21.0"),
        Message(0, 255, 4, 0, 0, "00" * 26),
    ],
    ids=["message type", "line break", "stream payload"],
)
@pytest.mark.parametrize("sleeping", [False, True])
@pytest.mark.parametrize(
    ("message_schema", "wake_up"), WAKE_UP_MESSAGES, indirect=["message_schema"]
)
async def test_send_invalid_message(
    gateway: Gateway,
    message_to_send: Message,
    node: Node,
    sleeping: bool,
    transport: MockTransport,
    wake_up: str,
) -> None:
    """Test that an invalid message is refused and not kept for a sleeping node."""
    node.sleeping = sleeping

    with pytest.raises(InvalidMessageError):
        await gateway.send(message_to_send)

    transport.messages.append(wake_up)
    await anext(gateway.listen())

    assert not transport.writes


@pytest.mark.parametrize("command", list(Command))
@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
async def test_listen_all_message_types(
    command: Command,
    gateway: Gateway,
    message_schema: MessageSchema,
    transport: MockTransport,
) -> None:
    """Test that each valid message from a known node and child is received."""
    node = Node(node_id=1, node_type=17, protocol_version="2.0")
    # A child of this type has no limit on the value types.
    node.add_child(1, Presentation.S_ARDUINO_NODE)
    gateway.nodes[1] = node
    protocol = message_schema.protocol
    child_id = 255 if command in STRICT_SYSTEM_COMMAND_TYPES else 1
    # The version is a valid payload for a version and a battery level message.
    payloads: dict[tuple[int, int], str] = {
        (Command.stream, Stream.ST_FIRMWARE_CONFIG_REQUEST): "00" * 10,
        (Command.stream, Stream.ST_FIRMWARE_REQUEST): "00" * 6,
    }
    messages = [
        Message(
            1,
            child_id,
            command,
            0,
            message_type,
            payloads.get((command, message_type), protocol.version),
        )
        for message_type in sorted(protocol.get_message_types(command))
    ]
    transport.messages.extend(message_to_line(message) for message in messages)
    listener = gateway.listen()

    assert [await anext(listener) for _ in messages] == messages


@pytest.mark.parametrize(
    "message",
    ["1;0;1;0;0;20.0\n", "1;255;3;0;0;50\n"],
    ids=["set", "battery level"],
)
async def test_missing_node_unset_protocol_version(
    message: str, transport: MockTransport
) -> None:
    """Test the answers to an unknown node before the gateway reports its version."""
    gateway = Gateway(transport, Config(protocol_version="2.0"))
    transport.messages.append(message)

    with LogsMessageError(MissingNodeError):
        await anext(gateway.listen())

    # First the version request, then the presentation request.
    assert transport.writes == ["0;255;3;0;2;\n", "1;255;3;0;19;\n"]


@pytest.mark.usefixtures("child")
@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
async def test_unset_protocol_version(
    message: Message,
    node: Node,
    transport: MockTransport,
) -> None:
    """Test gateway listen."""
    gateway = Gateway(transport)
    gateway.nodes[0] = node
    cmd = message_to_line(message)

    async with gateway:
        msg = await anext(gateway.listen())

    assert message_to_line(msg) == cmd
    # The version is requested on connect and again after the message.
    version_request = message_to_line(Message(0, 255, 3, 0, 2, ""))
    assert transport.writes == [version_request] * 2


async def test_config_protocol_version(transport: MockTransport) -> None:
    """Test that the configured version is used until the gateway reports its own."""
    message = Message(1, 0, 1, 0, 47, "test")  # V_TEXT, added in 2.0
    gateway = Gateway(transport, Config(protocol_version="2.2.0"))

    assert gateway.protocol.version == "2.2"
    assert gateway.protocol_version is None

    await gateway.send(message)

    assert transport.writes == ["1;0;1;0;47;test\n"]

    transport.messages.append("0;255;3;0;2;1.5.4\n")
    await anext(gateway.listen())

    assert gateway.protocol.version == "1.5"
    assert gateway.protocol_version == "1.5.4"
    with pytest.raises(InvalidMessageError):
        await gateway.send(message)


def test_config_invalid_protocol_version(transport: MockTransport) -> None:
    """Test that an invalid configured version is refused."""
    with pytest.raises(ValueError, match="Invalid protocol version"):
        Gateway(transport, Config(protocol_version="abc"))


@pytest.mark.parametrize("protocol_version", [None, "2.2"])
async def test_request_version_on_connect(
    protocol_version: str | None, transport: MockTransport
) -> None:
    """Test that the version is requested on each connect."""
    gateway = Gateway(transport, Config(protocol_version=protocol_version))
    transport.messages.append("0;255;3;0;2;2.3.2\n")

    async with gateway:
        assert transport.writes == ["0;255;3;0;2;\n"]
        await anext(gateway.listen())

    assert gateway.protocol_version == "2.3.2"

    # The gateway can have a new version after a reconnect.
    transport.messages.append("0;255;3;0;2;2.4.0\n")

    async with gateway:
        assert transport.writes == ["0;255;3;0;2;\n"] * 2
        assert gateway.protocol_version == "2.3.2"
        await anext(gateway.listen())

    assert gateway.protocol_version == "2.4.0"


async def test_request_version_error(tmp_path: Path, transport: MockTransport) -> None:
    """Test that a failed version request disconnects and leaves no task."""
    path = tmp_path / "persistence.json"
    gateway = Gateway(transport, Config(persistence_file=str(path)))
    tasks = asyncio.all_tasks()

    with (
        patch.object(transport, "write", side_effect=TransportError("Boom")),
        patch.object(transport, "disconnect") as disconnect,
        pytest.raises(TransportError, match="Boom"),
    ):
        await gateway.__aenter__()

    disconnect.assert_awaited_once_with()
    assert asyncio.all_tasks() == tasks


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


async def test_enter_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, transport: MockTransport
) -> None:
    """Test that a gateway can connect again and keeps its nodes."""
    monkeypatch.setattr(persistence, "SAVE_INTERVAL", 0.01)
    path = tmp_path / "persistence.json"
    transport.messages.append("1;255;0;0;17;2.0\n")
    gateway = Gateway(transport, Config(persistence_file=str(path)))

    async with gateway:
        await anext(gateway.listen())

    assert await read_saved_ids(path) == {"1"}
    node = gateway.nodes[1]
    transport.messages.append("2;255;0;0;17;2.0\n")

    async with gateway:
        await anext(gateway.listen())

        await wait_for_saved_ids(path, {"1", "2"})

    assert set(gateway.nodes) == {1, 2}
    assert gateway.nodes[1] is node


@pytest.mark.parametrize("message_schema", ["2.0"], indirect=True)
async def test_enter_again_presentation_request(
    gateway: Gateway, transport: MockTransport
) -> None:
    """Test that a node is asked to present again on a new connection."""
    # The gateway is asked for its version on each connect.
    writes = ["0;255;3;0;2;\n", "1;255;3;0;19;\n"]
    transport.messages.extend(["1;0;1;0;0;25.0\n", "1;0;1;0;0;25.0\n"])

    async with gateway:
        with pytest.raises(TransportFailedError):
            await anext(gateway.listen())

    assert transport.writes == writes
    transport.messages.append("1;0;1;0;0;25.0\n")

    async with gateway:
        with pytest.raises(TransportFailedError):
            await anext(gateway.listen())

    assert transport.writes == writes * 2


@pytest.mark.usefixtures("child")
@pytest.mark.parametrize(
    ("message_schema", "wake_up"), WAKE_UP_MESSAGES, indirect=["message_schema"]
)
async def test_remove_node(
    gateway: Gateway, node: Node, transport: MockTransport, wake_up: str
) -> None:
    """Test that a removed node gets no message that waited for it."""
    node.sleeping = True
    await gateway.send(Message(0, 0, 1, 0, 0, "20.0"))

    gateway.remove_node(0)

    assert 0 not in gateway.nodes

    # A new node with the same id presents and wakes up.
    transport.messages.extend(
        [
            f"0;255;0;0;17;{gateway.protocol_version}\n",
            "0;0;0;0;6;test child 0\n",
            wake_up,
        ]
    )
    for _ in range(3):
        await anext(gateway.listen())

    assert not transport.writes


@pytest.mark.parametrize(
    "message_schema", [version for version, _ in WAKE_UP_MESSAGES], indirect=True
)
async def test_remove_node_presentation_request(
    gateway: Gateway, transport: MockTransport
) -> None:
    """Test that a node that is removed is asked to present again."""
    request = "1;255;3;0;19;\n"
    transport.messages.append("1;0;1;0;0;25.0\n")
    with LogsMessageError(MissingNodeError):
        await anext(gateway.listen())

    assert transport.writes == [request]

    transport.messages.append(f"1;255;0;0;17;{gateway.protocol_version}\n")
    await anext(gateway.listen())
    gateway.remove_node(1)
    transport.messages.append("1;0;1;0;0;25.0\n")
    with LogsMessageError(MissingNodeError):
        await anext(gateway.listen())

    assert transport.writes == [request] * 2


@pytest.mark.usefixtures("child")
@pytest.mark.parametrize(
    ("message_schema", "wake_up"), WAKE_UP_MESSAGES, indirect=["message_schema"]
)
async def test_remove_node_during_wake_up(
    gateway: Gateway, node: Node, transport: MockTransport, wake_up: str
) -> None:
    """Test that a node can be removed while its messages are written."""
    node.sleeping = True
    node.add_child(1, 6)
    await gateway.send(Message(0, 0, 1, 0, 0, "20.0"))
    await gateway.send(Message(0, 1, 1, 0, 0, "20.0"))
    transport.messages.extend([wake_up, "0;0;1;0;0;21.0\n"])
    write = transport.write

    async def write_and_remove(message: Message) -> None:
        """Remove the node while the first message is written."""
        await write(message)
        if 0 in gateway.nodes:
            gateway.remove_node(0)

    with patch.object(transport, "write", side_effect=write_and_remove):
        await anext(gateway.listen())

    assert transport.writes == ["0;0;1;0;0;20.0\n"]

    # Listen goes on with the next message.
    with LogsMessageError(MissingNodeError):
        await anext(gateway.listen())


def test_remove_node_unknown(gateway: Gateway) -> None:
    """Test that an unknown node can't be removed."""
    with pytest.raises(MissingNodeError):
        gateway.remove_node(1)


@pytest.mark.usefixtures("child")
@pytest.mark.parametrize(
    ("message_schema", "wake_up"), WAKE_UP_MESSAGES, indirect=["message_schema"]
)
async def test_remove_child(
    gateway: Gateway, node: Node, transport: MockTransport, wake_up: str
) -> None:
    """Test that a removed child gets no message that waited for it."""
    node.sleeping = True
    node.add_child(1, 6)
    await gateway.send(Message(0, 0, 1, 0, 0, "20.0"))
    await gateway.send(Message(0, 1, 1, 0, 0, "21.0"))

    gateway.remove_child(0, 0)

    assert list(node.children) == [1]

    transport.messages.append(wake_up)
    await anext(gateway.listen())

    assert transport.writes == ["0;1;1;0;0;21.0\n"]


@pytest.mark.usefixtures("node")
def test_remove_child_unknown(gateway: Gateway) -> None:
    """Test that an unknown child or a child of an unknown node can't be removed."""
    with pytest.raises(MissingNodeError):
        gateway.remove_child(1, 0)
    with pytest.raises(MissingChildError):
        gateway.remove_child(0, 0)
