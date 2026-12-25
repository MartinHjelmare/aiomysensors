"""Test the message model."""

from dataclasses import FrozenInstanceError, replace
import re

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
@pytest.mark.parametrize(
    "message",
    [
        Message(),
        Message(1, 255, 3, 0, 0, "57"),
        Message(1, 5, 3, 0, 3),  # An id request can have any child id.
        Message(0, 0, 0, 1, 0, " ;/ "),
        Message(1, 255, 4, 0, 0, "0"),  # The echo of an empty stream payload.
    ],
)
def test_validate(message_schema: MessageSchema, message: Message) -> None:
    """Test validation of a valid message."""
    message_schema.validate(message)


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
        Message(payload="1\n2;1;1;0;0;1"),
        Message(payload="1\r"),
    ],
)
def test_validate_bad_message(message_schema: MessageSchema, message: Message) -> None:
    """Test validation of a bad message."""
    with pytest.raises(InvalidMessageError):
        message_schema.validate(message)


@pytest.mark.parametrize(
    "message",
    [
        Message(1, 1, 1, 0, 0, "a" * 51),
        Message(1, 255, 4, 0, 0, ""),
        Message(1, 255, 4, 0, 0, "0a"),
        Message(1, 255, 4, 0, 0, "0A" * 25),
    ],
)
def test_validate_to_send(message_schema: MessageSchema, message: Message) -> None:
    """Test validation of a valid message to send."""
    message_schema.validate_to_send(message)


@pytest.mark.parametrize(
    ("message", "error"),
    [
        (Message(message_type=999), "message type"),
        (Message(1, 255, 4, 0, 0, "0A" * 26), "at most 25 bytes, got 26"),
        (Message(1, 255, 4, 0, 0, "0A0"), "two hex digits"),
        (Message(1, 255, 4, 0, 0, "0G"), "two hex digits"),
        (Message(1, 255, 4, 0, 0, "0A 0A"), "two hex digits"),
        (Message(1, 255, 4, 0, 0, "é0"), "two hex digits"),
    ],
)
def test_validate_to_send_bad_message(
    message_schema: MessageSchema, message: Message, error: str
) -> None:
    """Test validation of a bad message to send."""
    with pytest.raises(InvalidMessageError, match=error):
        message_schema.validate_to_send(message)


def test_validate_bad_ack(message_schema: MessageSchema) -> None:
    """Test validation of a bad ack."""
    with pytest.raises(InvalidMessageError):
        message_schema.validate(replace(Message(), ack=2))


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


def test_from_fields() -> None:
    """Test creating a message from text fields."""
    message = Message.from_fields(["1", "2", "1", "1", "47", " a;b "])

    assert message == Message(1, 2, 1, 1, 47, " a;b ")


@pytest.mark.parametrize(
    "fields",
    [
        ["bad", "0", "0", "0", "0", "0"],
        ["0", "bad", "0", "0", "0", "0"],
        ["0", "0", "bad", "0", "0", "0"],
        ["0", "0", "0", "bad", "0", "0"],
        ["0", "0", "0", "3", "0", "0"],
        ["0", "0", "0", "0", "bad", "0"],
        ["0", "0", "0", "0", "0"],
        ["0", "0", "0", "0", "0", "0", "0"],
    ],
)
def test_from_bad_fields(fields: list[str]) -> None:
    """Test that the error for bad fields shows the fields."""
    with pytest.raises(InvalidMessageError, match=re.escape(str(fields))):
        Message.from_fields(fields)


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
def test_validate_last_message_type(
    message_schema: MessageSchema, child_id: int, command: int, last_type: int
) -> None:
    """Test that a version only accepts the message types that it has."""
    message_schema.validate(Message(1, child_id, command, 0, last_type))

    with pytest.raises(InvalidMessageError, match="message type must one of"):
        message_schema.validate(Message(1, child_id, command, 0, last_type + 1))


def test_old_type_names() -> None:
    """Test that the old name of a type is an alias for the new name."""
    assert Presentation.S_LIGHT is Presentation.S_BINARY
    assert SetReq.V_LIGHT is SetReq.V_STATUS
    assert SetReq.V_HEATER is SetReq.V_HVAC_FLOW_STATE
    assert SetReq.V_HEATER_SW is SetReq.V_HVAC_SPEED
    assert Internal.I_HEARTBEAT is Internal.I_HEARTBEAT_REQUEST
