"""Test the message model."""

from dataclasses import FrozenInstanceError

import pytest

from aiomysensors.exceptions import InvalidMessageError
from aiomysensors.model.const import (
    Command,
    Internal,
    Presentation,
    SetReq,
    Stream,
)
from aiomysensors.model.message import Message, MessageSchema
from aiomysensors.model.protocol import PROTOCOL_VERSIONS


@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
def test_dump(message_schema: MessageSchema) -> None:
    """Test dump of message."""
    msg = Message()

    cmd = msg.to_string(message_schema)

    assert cmd == "0;0;0;0;0;\n"

    msg = Message(1, 255, 3, 0, 0, "57")

    cmd = msg.to_string(message_schema)

    assert cmd == "1;255;3;0;0;57\n"


@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
@pytest.mark.parametrize(
    "message",
    [
        Message(node_id=-1),
        Message(node_id=256),
        Message(child_id=-1),
        Message(child_id=256),
        Message(command=-1),
        Message(command=5),
        Message(message_type=-1),
        Message(message_type=999),
        Message(child_id=5, command=3),
        Message(child_id=255, command=1),
    ],
)
def test_dump_bad_message(message_schema: MessageSchema, message: Message) -> None:
    """Test dump of bad message."""
    with pytest.raises(InvalidMessageError):
        message.to_string(message_schema)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("node_id", 2),
        ("child_id", 2),
        ("command", 2),
        ("ack", 1),
        ("message_type", 2),
        ("payload", "21.0"),
    ],
)
def test_immutable(field: str, value: object) -> None:
    """Test that a message can't be changed."""
    msg = Message(1, 1, 1, 0, 0, "20.0")

    with pytest.raises(FrozenInstanceError):
        setattr(msg, field, value)

    assert msg == Message(1, 1, 1, 0, 0, "20.0")
    assert hash(msg) == hash(Message(1, 1, 1, 0, 0, "20.0"))


@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
def test_load(message_schema: MessageSchema) -> None:
    """Test load of message."""
    msg = Message.from_string("1;255;3;0;0;57\n", message_schema)
    assert msg.node_id == 1
    assert msg.child_id == 255
    assert msg.command == 3
    assert msg.ack == 0
    assert msg.message_type == 0
    assert msg.payload == "57"


@pytest.mark.parametrize("message_schema", ["2.0", "2.1", "2.2", "2.3"], indirect=True)
@pytest.mark.parametrize(
    ("line", "payload"),
    [
        ("1;1;1;0;47;a;b;c\n", "a;b;c"),
        ("1;1;1;0;47;a;b;c", "a;b;c"),
        ("1;1;1;0;47;text with end space \n", "text with end space "),
        ("1;1;1;0;47; \r\n", " "),
        ("1;1;1;0;47;;\n", ";"),
    ],
)
def test_load_payload(message_schema: MessageSchema, line: str, payload: str) -> None:
    """Test load of message keeps the payload as it is."""
    msg = Message.from_string(line, message_schema)
    assert msg.node_id == 1
    assert msg.child_id == 1
    assert msg.command == 1
    assert msg.ack == 0
    assert msg.message_type == 47
    assert msg.payload == payload


@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
def test_load_internal_id_request(message_schema: MessageSchema) -> None:
    """Test load internal id request message."""
    msg = Message.from_string("1;5;3;0;3;\n", message_schema)
    assert msg.node_id == 1
    assert msg.child_id == 5
    assert msg.command == 3
    assert msg.ack == 0
    assert msg.message_type == 3
    assert msg.payload == ""


@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
def test_load_bad_message(message_schema: MessageSchema) -> None:
    """Test load of bad message."""
    # Message that fails on bad node id
    with pytest.raises(InvalidMessageError):
        Message.from_string("bad;0;0;0;0;0\n", message_schema)

    # Message that fails on bad child id
    with pytest.raises(InvalidMessageError):
        Message.from_string("0;bad;0;0;0;0\n", message_schema)

    # Message that fails on bad command type
    with pytest.raises(InvalidMessageError):
        Message.from_string("0;0;bad;0;0;0\n", message_schema)

    # Message that fails on bad ack flag
    with pytest.raises(InvalidMessageError):
        Message.from_string("0;0;0;bad;0;0\n", message_schema)

    # Message that fails on bad message type
    with pytest.raises(InvalidMessageError):
        Message.from_string("0;0;0;0;bad;0\n", message_schema)

    # Message with too few fields
    with pytest.raises(InvalidMessageError):
        Message.from_string("0;0;0;0;0\n", message_schema)

    # Message that fails on range of node id
    with pytest.raises(InvalidMessageError):
        Message.from_string("300;0;0;0;0;0\n", message_schema)

    # Message that fails on range of child id
    with pytest.raises(InvalidMessageError):
        Message.from_string("0;300;0;0;0;0\n", message_schema)

    # Message that fails on range of command type
    with pytest.raises(InvalidMessageError):
        Message.from_string("0;0;-1;0;0;0\n", message_schema)

    # Message that fails on range of ack flag
    with pytest.raises(InvalidMessageError):
        Message.from_string("0;0;0;3;0;0\n", message_schema)

    # Message with incorrect child id and command type combination
    with pytest.raises(InvalidMessageError):
        Message.from_string("1;5;3;0;0;0\n", message_schema)

    # Message with incorrect child id and command type combination
    with pytest.raises(InvalidMessageError):
        Message.from_string("1;255;1;0;0;0\n", message_schema)


@pytest.mark.parametrize(
    ("message_schema", "child_id", "command", "last_type"),
    [
        ("1.4", 1, Command.presentation, Presentation.S_SCENE_CONTROLLER),
        ("1.5", 1, Command.presentation, Presentation.S_MOISTURE),
        ("2.0", 1, Command.presentation, Presentation.S_WATER_QUALITY),
        ("2.1", 1, Command.presentation, Presentation.S_WATER_QUALITY),
        ("2.2", 1, Command.presentation, Presentation.S_WATER_QUALITY),
        ("2.3", 1, Command.presentation, Presentation.S_WATER_QUALITY),
        ("1.4", 1, Command.set, SetReq.V_CURRENT),
        ("1.5", 1, Command.set, SetReq.V_HVAC_FLOW_MODE),
        ("2.0", 1, Command.set, SetReq.V_POWER_FACTOR),
        ("2.1", 1, Command.set, SetReq.V_POWER_FACTOR),
        ("2.2", 1, Command.set, SetReq.V_POWER_FACTOR),
        ("2.3", 1, Command.set, SetReq.V_POWER_FACTOR),
        ("1.4", 1, Command.req, SetReq.V_CURRENT),
        ("1.5", 1, Command.req, SetReq.V_HVAC_FLOW_MODE),
        ("2.0", 1, Command.req, SetReq.V_POWER_FACTOR),
        ("2.1", 1, Command.req, SetReq.V_POWER_FACTOR),
        ("2.2", 1, Command.req, SetReq.V_POWER_FACTOR),
        ("2.3", 1, Command.req, SetReq.V_POWER_FACTOR),
        ("1.4", 255, Command.internal, Internal.I_GATEWAY_READY),
        ("1.5", 255, Command.internal, Internal.I_NONCE_RESPONSE),
        ("2.0", 255, Command.internal, Internal.I_DEBUG),
        ("2.1", 255, Command.internal, Internal.I_DEBUG),
        ("2.2", 255, Command.internal, Internal.I_POST_SLEEP_NOTIFICATION),
        ("2.3", 255, Command.internal, Internal.I_POST_SLEEP_NOTIFICATION),
        ("1.4", 255, Command.stream, Stream.ST_IMAGE),
        ("1.5", 255, Command.stream, Stream.ST_IMAGE),
        ("2.0", 255, Command.stream, Stream.ST_IMAGE),
        ("2.1", 255, Command.stream, Stream.ST_IMAGE),
        ("2.2", 255, Command.stream, Stream.ST_IMAGE),
        ("2.3", 255, Command.stream, Stream.ST_FIRMWARE_RESPONSE_RLE),
    ],
    indirect=["message_schema"],
)
def test_load_last_message_type(
    message_schema: MessageSchema, child_id: int, command: int, last_type: int
) -> None:
    """Test that a version only accepts the message types that it has."""
    line = f"1;{child_id};{command};0;{{}};\n"

    msg = Message.from_string(line.format(int(last_type)), message_schema)

    assert msg.message_type == last_type

    with pytest.raises(InvalidMessageError, match="message type must one of"):
        Message.from_string(line.format(last_type + 1), message_schema)


def test_old_type_names() -> None:
    """Test that the old name of a type is an alias for the new name."""
    assert Presentation.S_LIGHT is Presentation.S_BINARY
    assert SetReq.V_LIGHT is SetReq.V_STATUS
    assert SetReq.V_HEATER is SetReq.V_HVAC_FLOW_STATE
    assert SetReq.V_HEATER_SW is SetReq.V_HVAC_SPEED
    assert Internal.I_HEARTBEAT is Internal.I_HEARTBEAT_REQUEST
