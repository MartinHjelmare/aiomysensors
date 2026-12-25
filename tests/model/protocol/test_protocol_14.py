"""Test protocol 1.4."""

from collections.abc import Generator, Iterable
from contextlib import AbstractContextManager
from contextlib import ExitStack as DefaultContext
import time
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from aiomysensors.exceptions import (
    InvalidMessageError,
    MissingChildError,
    MissingNodeError,
    TooManyNodesError,
)
from aiomysensors.gateway import Gateway
from aiomysensors.model.message import Message
from aiomysensors.model.node import Node
from aiomysensors.model.protocol import PROTOCOL_VERSIONS, get_protocol
from aiomysensors.transport import message_to_line
from tests.common import (
    DEFAULT_CHILD,
    DEFAULT_NODE_CHILD_SERIALIZED,
    NODE_CHILD_SERIALIZED,
    NODE_SERIALIZED,
    LogsMessageError,
    MockTransport,
)

CHILD_PRESENTATION = dict(NODE_SERIALIZED)
CHILD_PRESENTATION["children"] = {0: DEFAULT_CHILD}


@pytest.fixture(name="mock_time")
def mock_time_fixture() -> Generator[MagicMock]:
    """Mock time."""
    with patch("aiomysensors.model.protocol.protocol_14.time") as mock_time:
        mock_time.localtime.return_value = time.gmtime(123456789)
        yield mock_time


@pytest.mark.usefixtures("command", "node_before")
@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
@pytest.mark.parametrize(
    ("command", "context", "node_before", "node_after"),
    [
        (
            Message(0, 255, 0, 0, 17, "2.0"),  # command
            DefaultContext(),  # context
            None,  # node_before
            NODE_SERIALIZED,  # node_after
        ),  # Node presentation
        (
            Message(0, 0, 0, 0, 6, "test child 0"),  # command
            DefaultContext(),  # context
            NODE_SERIALIZED,  # node_before
            CHILD_PRESENTATION,  # node_after
        ),  # Child presentation
        (
            Message(0, 1, 0, 0, 0, "child 1"),  # command
            LogsMessageError(MissingNodeError),  # context
            None,  # node_before
            None,  # node_after
        ),  # Child presentation, missing node
    ],
    indirect=["command", "node_before"],
)
async def test_presentation(
    context: AbstractContextManager,
    node_after: dict[str, Any],
    gateway: Gateway,
) -> None:
    """Test presentation command."""
    with context:
        await anext(gateway.listen())

    for _node in gateway.nodes.values():
        assert _node.to_dict() == node_after


@pytest.mark.parametrize("protocol_version", list(PROTOCOL_VERSIONS))
async def test_presentation_gateway_protocol_version(
    protocol_version: str,
    transport: MockTransport,
) -> None:
    """Test that gateway presentation sets protocol version."""
    gateway = Gateway(transport)
    message = Message(0, 255, 0, 0, 17, protocol_version)
    command = message_to_line(message)
    transport.messages.append(command)
    gateway_protocol_version: str | None
    gateway_protocol_version = gateway.protocol_version
    assert gateway_protocol_version is None

    msg = await anext(gateway.listen())

    assert message_to_line(msg) == command
    gateway_protocol_version = gateway.protocol_version
    assert gateway_protocol_version == protocol_version
    assert gateway.protocol is get_protocol(protocol_version)


async def present_node(
    gateway: Gateway, transport: MockTransport, messages: list[str]
) -> None:
    """Receive the messages of node 1, one at a time."""
    for line in messages:
        transport.messages.append(f"{line}\n")
        await anext(gateway.listen())


def node_start(protocol_version: str) -> list[str]:
    """Return the messages that node 1 sends when it starts."""
    return [
        f"1;255;0;0;17;{protocol_version}",
        "1;255;3;0;11;test node 1",
        "1;255;3;0;12;1.0",
        "1;1;0;0;3;relay",
        "1;2;0;0;6;temperature",
    ]


@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
async def test_node_presentation_again(
    gateway: Gateway, transport: MockTransport
) -> None:
    """Test that a node keeps its data when it presents again."""
    protocol_version = gateway.protocol.version
    await present_node(
        gateway,
        transport,
        [
            *node_start(protocol_version),
            "1;1;1;0;2;1",
            "1;2;1;0;0;21.5",
            "1;255;3;0;0;87",
        ],
    )
    node_before = gateway.nodes[1].to_dict()

    # The node presents again as a repeater node.
    await present_node(gateway, transport, [f"1;255;0;0;18;{protocol_version}"])

    node = gateway.nodes[1]
    assert node.to_dict() == node_before | {"node_type": 18}
    assert node.sketch_name == "test node 1"
    assert node.sketch_version == "1.0"
    assert node.battery_level == 87
    assert node.children[1].values == {2: "1"}
    assert node.children[2].values == {0: "21.5"}


@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
async def test_node_presentation_again_protocol_version(
    gateway: Gateway, transport: MockTransport
) -> None:
    """Test that a node that presents again gets the new protocol version."""
    await present_node(gateway, transport, node_start("1.5"))

    await present_node(gateway, transport, ["1;255;0;0;17;2.3.2"])

    node = gateway.nodes[1]
    assert node.protocol_version == "2.3.2"
    assert list(node.children) == [1, 2]


@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
async def test_node_presentation_again_sleeping_reboot(
    gateway: Gateway, transport: MockTransport
) -> None:
    """Test that a node that presents again is awake and needs no reboot."""
    protocol_version = gateway.protocol.version
    await present_node(gateway, transport, node_start(protocol_version))
    node = gateway.nodes[1]
    node.sleeping = True
    node.reboot = True

    await present_node(gateway, transport, [f"1;255;0;0;17;{protocol_version}"])

    assert node is gateway.nodes[1]
    assert node.sleeping is False
    assert node.reboot is False

    transport.writes.clear()
    await present_node(gateway, transport, ["1;1;1;0;2;1"])

    # No reboot request is sent.
    assert transport.writes == []


@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
async def test_child_presentation_again(
    gateway: Gateway, transport: MockTransport
) -> None:
    """Test that a child that presents again with the same type keeps its values."""
    await present_node(
        gateway, transport, [*node_start(gateway.protocol.version), "1;1;1;0;2;1"]
    )

    await present_node(gateway, transport, ["1;1;0;0;3;new relay"])

    child = gateway.nodes[1].children[1]
    assert child.child_type == 3
    assert child.description == "new relay"
    assert child.values == {2: "1"}

    # The node can get its last value after a restart.
    transport.writes.clear()
    await present_node(gateway, transport, ["1;1;2;0;2;"])

    assert transport.writes == ["1;1;1;0;2;1\n"]


@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
async def test_child_presentation_new_type(
    gateway: Gateway, transport: MockTransport
) -> None:
    """Test that a child that presents again with a new type is replaced."""
    await present_node(
        gateway, transport, [*node_start(gateway.protocol.version), "1;1;1;0;2;1"]
    )

    await present_node(gateway, transport, ["1;1;0;0;4;dimmer"])

    child = gateway.nodes[1].children[1]
    assert child.child_type == 4
    assert child.description == "dimmer"
    assert child.values == {}


@pytest.mark.parametrize(
    "payload",
    ["abc", "", "2.x", "-1", pytest.param("2." + "9" * 5000, id="too many digits")],
)
@pytest.mark.parametrize(
    ("command_type", "message_type", "writes"),
    [
        (0, 17, ["0;255;3;0;2;\n"]),  # gateway presentation
        # An invalid version is not answered with a new version request.
        (3, 2, []),  # internal version
    ],
)
async def test_invalid_gateway_protocol_version(
    command_type: int,
    message_type: int,
    writes: list[str],
    payload: str,
    transport: MockTransport,
) -> None:
    """Test that an invalid gateway version is rejected and changes no state."""
    gateway = Gateway(transport)
    invalid_message = Message(0, 255, command_type, 0, message_type, payload)
    transport.messages.append(message_to_line(invalid_message))

    with LogsMessageError(InvalidMessageError, match=f"protocol version.*'{payload}'"):
        await anext(gateway.listen())

    assert gateway.protocol_version is None
    assert gateway.protocol is get_protocol("1.4")
    assert not gateway.nodes
    assert transport.writes == writes
    transport.writes.clear()

    # The version is still missing, so the next other message requests it.
    transport.messages.append("0;255;3;0;6;\n")

    await anext(gateway.listen())

    assert "0;255;3;0;2;\n" in transport.writes

    valid_message = Message(0, 255, command_type, 0, message_type, "2.2")
    transport.messages.append(message_to_line(valid_message))

    await anext(gateway.listen())

    gateway_protocol_version: str | None = gateway.protocol_version
    assert gateway_protocol_version == "2.2"
    assert gateway.protocol is get_protocol("2.2")
    nodes = {node_id: node.to_dict() for node_id, node in gateway.nodes.items()}

    # An invalid version does not replace a known version.
    transport.messages.append(message_to_line(invalid_message))

    with LogsMessageError(InvalidMessageError, match=f"protocol version.*'{payload}'"):
        await anext(gateway.listen())

    assert gateway.protocol_version == "2.2"
    assert gateway.protocol is get_protocol("2.2")
    # A known gateway node does not change either.
    assert {node_id: node.to_dict() for node_id, node in gateway.nodes.items()} == nodes


@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
@pytest.mark.parametrize(
    "command",
    [
        Message(7, 3, 1, 0, 0, "25.0"),  # Set message
        Message(7, 3, 2, 0, 0),  # Req message
    ],
    indirect=True,
)
@pytest.mark.usefixtures("command")
async def test_missing_child_ids(gateway: Gateway) -> None:
    """Test that the missing child error holds the node id and the child id."""
    gateway.nodes[7] = Node(node_id=7, node_type=17, protocol_version="2.0")

    with LogsMessageError(
        MissingChildError, match="Child 3 on node 7 not found"
    ) as errors:
        await anext(gateway.listen())

    error = errors[0]
    assert isinstance(error, MissingChildError)
    assert error.node_id == 7
    assert error.child_id == 3


@pytest.mark.usefixtures("command", "node_before")
@pytest.mark.parametrize("message_schema", ["1.4", "1.5"], indirect=True)
@pytest.mark.parametrize(
    ("command", "context", "node_before", "values_after", "writes", "node_attributes"),
    [
        (
            Message(0, 0, 1, 0, 0, "25.0"),  # command
            DefaultContext(),  # context
            NODE_CHILD_SERIALIZED,  # node_before
            {0: "25.0"},  # values_after
            [],  # writes
            {"reboot": False},  # node_attributes
        ),  # Set message
        (
            Message(0, 0, 1, 0, 0, "25.0"),  # command
            DefaultContext(),  # context
            NODE_CHILD_SERIALIZED,  # node_before
            {0: "25.0"},  # values_after
            ["0;255;3;0;13;\n"],  # writes
            {"reboot": True},  # node_attributes
        ),  # Set message, with node reboot true
        (
            Message(0, 0, 1, 0, 0, "25.0"),  # command
            LogsMessageError(MissingNodeError),  # context
            None,  # node_before
            None,  # values_after
            [],  # writes
            {"reboot": False},  # node_attributes
        ),  # Missing node
        (
            Message(0, 0, 1, 0, 0, "25.0"),  # command
            LogsMessageError(MissingChildError),  # context
            NODE_SERIALIZED,  # node_before
            None,  # values_after
            [],  # writes
            {"reboot": False},  # node_attributes
        ),  # Missing child
        (
            Message(0, 0, 1, 0, 1, "50.0"),  # command
            DefaultContext(),  # context
            NODE_CHILD_SERIALIZED,  # node_before
            {0: "20.0", 1: "50.0"},  # values_after
            [],  # writes
            {"reboot": False},  # node_attributes
        ),  # Value type that the table does not name for the child type
    ],
    indirect=["command", "node_before"],
)
async def test_set(
    context: AbstractContextManager,
    values_after: dict[str, str],
    writes: list[str],
    node_attributes: dict[str, Any],
    gateway: Gateway,
    transport: MockTransport,
) -> None:
    """Test set command."""
    for attribute, value in node_attributes.items():
        for node in gateway.nodes.values():
            setattr(node, attribute, value)

    with context:
        await anext(gateway.listen())

    for node in gateway.nodes.values():
        for child in node.children.values():
            assert child.values == values_after

    assert transport.writes == writes


@pytest.mark.usefixtures("command", "node_before")
@pytest.mark.parametrize("message_schema", ["1.4", "1.5"], indirect=True)
@pytest.mark.parametrize(
    ("command", "context", "node_before", "values_after", "writes"),
    [
        (
            Message(0, 0, 2, 0, 0),  # command
            DefaultContext(),  # context
            NODE_CHILD_SERIALIZED,  # node_before
            {0: "20.0"},  # values_after
            ["0;0;1;0;0;20.0\n"],  # writes
        ),  # Req message
        (
            Message(0, 0, 2, 0, 0),  # command
            DefaultContext(),  # context
            DEFAULT_NODE_CHILD_SERIALIZED,  # node_before
            {},  # values_after
            [],  # writes
        ),  # Req message, with missing child value
        (
            Message(0, 0, 2, 0, 0),  # command
            LogsMessageError(MissingNodeError),  # context
            None,  # node_before
            None,  # values_after
            [],  # writes
        ),  # Missing node
        (
            Message(0, 0, 2, 0, 0),  # command
            LogsMessageError(MissingChildError),  # context
            NODE_SERIALIZED,  # node_before
            None,  # values_after
            [],  # writes
        ),  # Missing child
    ],
    indirect=["command", "node_before"],
)
async def test_req(
    context: AbstractContextManager,
    values_after: dict[str, str],
    writes: list[str],
    gateway: Gateway,
    transport: MockTransport,
) -> None:
    """Test req command."""
    with context:
        await anext(gateway.listen())

    for node in gateway.nodes.values():
        for child in node.children.values():
            assert child.values == values_after

    assert transport.writes == writes


@pytest.mark.usefixtures("command")
@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
@pytest.mark.parametrize(
    ("command", "context"),
    [
        (
            Message(0, 255, 3, 0, 2, "2.0"),  # command
            DefaultContext(),  # context
        ),  # gateway version
        (
            "0;255;3;0;9999999;\n",  # command
            LogsMessageError(InvalidMessageError),  # context
        ),  # Invalid message
        (
            Message(0, 255, 3, 0, 10, ""),  # command
            DefaultContext(),  # context
        ),  # Message without special handler
    ],
    indirect=["command"],
)
async def test_internal(context: AbstractContextManager, gateway: Gateway) -> None:
    """Test internal command."""
    with context:
        await anext(gateway.listen())


@pytest.mark.usefixtures("command", "node_before")
@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
@pytest.mark.parametrize(
    ("command", "context", "node_before"),
    [
        (
            Message(0, 255, 4, 0, 5),  # command
            LogsMessageError(MissingNodeError),  # context
            None,  # node_before
        ),  # Missing node
        (
            "0;255;4;0;9999999\n",  # command
            LogsMessageError(InvalidMessageError),  # context
            NODE_CHILD_SERIALIZED,  # node_before
        ),  # Invalid message
        (
            Message(0, 255, 4, 0, 5),  # command
            DefaultContext(),  # context
            NODE_CHILD_SERIALIZED,  # node_before
        ),  # Message without special handler
    ],
    indirect=["command", "node_before"],
)
async def test_stream(context: AbstractContextManager, gateway: Gateway) -> None:
    """Test stream command."""
    with context:
        await anext(gateway.listen())


@pytest.mark.parametrize(
    "command",
    [Message(0, 255, 3, 0, 2, "2.0")],
    indirect=["command"],
)
async def test_internal_version(command: str, transport: MockTransport) -> None:
    """Test internal version command."""
    gateway = Gateway(transport)

    msg = await anext(gateway.listen())

    assert message_to_line(msg) == command
    assert gateway.protocol_version == "2.0"


async def test_internal_version_other_node(transport: MockTransport) -> None:
    """Test that a version from a node does not change the gateway version."""
    gateway = Gateway(transport)
    command = "1;255;3;0;2;2.0\n"
    transport.messages.append(command)

    msg = await anext(gateway.listen())

    assert message_to_line(msg) == command
    assert gateway.protocol_version is None
    assert gateway.protocol is get_protocol("1.4")


@pytest.mark.usefixtures("command")
@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
@pytest.mark.parametrize(
    ("command", "context", "nodes_before", "writes"),
    [
        (
            Message(255, 255, 3, 0, 3),  # command
            DefaultContext(),  # context
            [],  # nodes_before
            ["255;255;3;0;4;1\n"],  # writes
        ),  # Valid id request message
        (
            Message(255, 255, 3, 0, 3),  # command
            DefaultContext(),  # context
            [0, 1, 5],  # nodes_before
            ["255;255;3;0;4;6\n"],  # writes
        ),  # The next id is above the known ids
        (
            Message(255, 255, 3, 0, 3),  # command
            DefaultContext(),  # context
            [0, 1, 2, 254],  # nodes_before
            ["255;255;3;0;4;3\n"],  # writes
        ),  # The highest id is in use, a lower id is free
        (
            Message(255, 255, 3, 0, 3),  # command
            LogsMessageError(TooManyNodesError, match="All 254 node ids"),  # context
            range(255),  # nodes_before
            [],  # writes
        ),  # Too many nodes
    ],
    indirect=["command"],
)
async def test_internal_id_request(
    context: AbstractContextManager,
    nodes_before: Iterable[int],
    writes: list[str],
    gateway: Gateway,
    transport: MockTransport,
) -> None:
    """Test internal id request command."""
    for node_id in nodes_before:
        gateway.nodes[node_id] = Node(
            node_id=node_id,
            node_type=17,
            protocol_version="1.4",
        )

    with context:
        await anext(gateway.listen())

    assert transport.writes == writes


@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
@pytest.mark.parametrize(
    ("command", "metric", "writes"),
    [
        (
            Message(0, 255, 3, 0, 6),  # command
            True,  # metric
            ["0;255;3;0;6;M\n"],  # writes
        ),  # metric config message
        (
            Message(0, 255, 3, 0, 6),  # command
            False,  # metric
            ["0;255;3;0;6;I\n"],  # writes
        ),  # imperial config message
    ],
    indirect=["command"],
)
async def test_internal_config(
    command: str,
    metric: bool,
    writes: list[str],
    gateway: Gateway,
    transport: MockTransport,
) -> None:
    """Test internal config command."""
    gateway.config.metric = metric

    msg = await anext(gateway.listen())

    assert message_to_line(msg) == command
    assert transport.writes == writes


@pytest.mark.usefixtures("mock_time")
@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
@pytest.mark.parametrize(
    ("command", "writes"),
    [
        (
            Message(0, 255, 3, 0, 1),  # command
            ["0;255;3;0;1;123456789\n"],  # writes
        ),  # time message
    ],
    indirect=["command"],
)
async def test_internal_time(
    command: str,
    writes: list[str],
    gateway: Gateway,
    transport: MockTransport,
) -> None:
    """Test internal time command."""
    msg = await anext(gateway.listen())

    assert message_to_line(msg) == command
    assert transport.writes == writes


@pytest.mark.usefixtures("command", "node_before")
@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
@pytest.mark.parametrize(
    ("command", "context", "node_before", "battery_level"),
    [
        (
            Message(0, 255, 3, 0, 0, "55"),  # command
            LogsMessageError(MissingNodeError),  # context
            None,  # node_before
            100,  # battery level
        ),  # Missing node
        (
            Message(0, 255, 3, 0, 0, "55"),  # command
            DefaultContext(),  # context
            NODE_CHILD_SERIALIZED,  # node_before
            55,  # battery level
        ),  # battery level
        (
            Message(0, 255, 3, 0, 0, "50.5"),  # command
            DefaultContext(),  # context
            NODE_CHILD_SERIALIZED,  # node_before
            50,  # battery level
        ),  # battery level with decimals
        (
            Message(0, 255, 3, 0, 0, "250"),  # command
            DefaultContext(),  # context
            NODE_CHILD_SERIALIZED,  # node_before
            100,  # battery level
        ),  # battery level above the range
        (
            Message(0, 255, 3, 0, 0, "-3"),  # command
            DefaultContext(),  # context
            NODE_CHILD_SERIALIZED,  # node_before
            0,  # battery level
        ),  # battery level below the range
        *(
            (
                Message(0, 255, 3, 0, 0, payload),  # command
                LogsMessageError(
                    InvalidMessageError, match=f"battery level.*'{payload}'"
                ),  # context
                NODE_CHILD_SERIALIZED,  # node_before
                100,  # battery level
            )
            for payload in ("abc", "", "nan", "inf")
        ),  # invalid battery level
    ],
    indirect=["command", "node_before"],
)
async def test_internal_battery_level(
    context: AbstractContextManager,
    battery_level: int,
    gateway: Gateway,
) -> None:
    """Test internal battery level command."""
    with context:
        await anext(gateway.listen())

    for node in gateway.nodes.values():
        assert node.battery_level == battery_level


@pytest.mark.usefixtures("command", "node_before")
@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
@pytest.mark.parametrize(
    ("command", "context", "node_before", "sketch_name"),
    [
        (
            Message(0, 255, 3, 0, 11, "sketch name set ok"),  # command
            LogsMessageError(MissingNodeError),  # context
            None,  # node_before
            None,  # sketch_name
        ),  # Missing node
        (
            Message(0, 255, 3, 0, 11, "sketch name set ok"),  # command
            DefaultContext(),  # context
            NODE_CHILD_SERIALIZED,  # node_before
            "sketch name set ok",  # sketch_name
        ),  # sketch name
    ],
    indirect=["command", "node_before"],
)
async def test_internal_sketch_name(
    context: AbstractContextManager,
    sketch_name: str,
    gateway: Gateway,
) -> None:
    """Test internal sketch name command."""
    with context:
        await anext(gateway.listen())

    for node in gateway.nodes.values():
        assert node.sketch_name == sketch_name


@pytest.mark.usefixtures("command", "node_before")
@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
@pytest.mark.parametrize(
    ("command", "context", "node_before", "sketch_version"),
    [
        (
            Message(0, 255, 3, 0, 12, "1.2.3"),  # command
            LogsMessageError(MissingNodeError),  # context
            None,  # node_before
            None,  # sketch_version
        ),  # Missing node
        (
            Message(0, 255, 3, 0, 12, "1.2.3"),  # command
            DefaultContext(),  # context
            NODE_CHILD_SERIALIZED,  # node_before
            "1.2.3",  # sketch_version
        ),  # sketch version ok
    ],
    indirect=["command", "node_before"],
)
async def test_internal_sketch_version(
    context: AbstractContextManager,
    sketch_version: str,
    gateway: Gateway,
) -> None:
    """Test internal sketch version command."""
    with context:
        await anext(gateway.listen())

    for node in gateway.nodes.values():
        assert node.sketch_version == sketch_version
