"""Provide a MySensors message abstraction.

Validation should be done on a protocol level, i.e. not with gateway state.
"""

from __future__ import annotations

import binascii
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Self

from aiomysensors.exceptions import InvalidMessageError

from .const import (
    BROADCAST_ID,
    MAX_PAYLOAD_SIZE,
    NODE_ID_REQUEST_TYPES,
    STRICT_SYSTEM_COMMAND_TYPES,
    SYSTEM_CHILD_ID,
    VALID_SYSTEM_COMMAND_TYPES,
    Command,
)

if TYPE_CHECKING:
    from .protocol import ProtocolSpec

VALID_COMMANDS = frozenset(Command)


@dataclass(frozen=True, slots=True)
class Message:
    """Represent a message from the gateway."""

    node_id: int = 0
    child_id: int = 0
    command: int = 0
    ack: Literal[0, 1] = 0
    message_type: int = 0
    payload: str = ""

    @classmethod
    def from_fields(cls, fields: Sequence[str]) -> Self:
        """Create a message from the six text fields that a transport received.

        The fields are in the order of the message attributes.
        Raise InvalidMessageError if the fields are not a message.
        The message is not validated against a protocol version.
        """
        try:
            raw_node_id, raw_child_id, raw_command, raw_ack, raw_type, payload = fields
            node_id = int(raw_node_id)
            child_id = int(raw_child_id)
            command = int(raw_command)
            ack = int(raw_ack)
            message_type = int(raw_type)
        except ValueError as err:
            raise InvalidMessageError(
                f"Failed to parse fields {fields} to message: {err}"
            ) from err

        if ack not in (0, 1):
            raise InvalidMessageError(
                f"Failed to parse fields {fields} to message: "
                f"The ack must be either 0 or 1, got {ack}."
            )
        return cls(node_id, child_id, command, 1 if ack else 0, message_type, payload)


@dataclass
class MessageSchema:
    """Represent the message validation schema."""

    protocol: ProtocolSpec

    def validate(self, message: Message) -> None:
        """Validate a message.

        Raise InvalidMessageError if the message is not valid.
        """
        self.validate_node_id(message.node_id)
        self.validate_child_id(message.child_id, message.command, message.message_type)
        self.validate_ack(message.ack)
        self.validate_payload(message.payload)

    def validate_to_send(self, message: Message) -> None:
        """Validate a message that is sent to the gateway.

        Raise InvalidMessageError if the message is not valid.
        """
        self.validate(message)
        if message.command == Command.stream:
            self.validate_stream_payload(message.payload)

    def validate_node_id(self, node_id: int) -> None:
        """Validate the node id field."""
        if node_id < 0 or node_id > BROADCAST_ID:
            raise InvalidMessageError(
                f"The node_id must be between 0 and {BROADCAST_ID}, got {node_id}."
            )

    def validate_child_id(
        self,
        child_id: int,
        command: int,
        message_type: int,
    ) -> None:
        """Validate the child id field."""
        if child_id < 0 or child_id > SYSTEM_CHILD_ID:
            raise InvalidMessageError(
                f"The child_id must be between 0 and {SYSTEM_CHILD_ID}, got {child_id}."
            )

        self.validate_command(command, child_id)
        self.validate_message_type(message_type, command)

        if command == Command.internal and message_type in NODE_ID_REQUEST_TYPES:
            return

        if command in STRICT_SYSTEM_COMMAND_TYPES:
            valid_child_id = SYSTEM_CHILD_ID
            error = (
                f"When message command is {command}, child_id must be {SYSTEM_CHILD_ID}"
            )

            if child_id != valid_child_id:
                raise InvalidMessageError(error)

    def validate_command(self, command: int, child_id: int) -> None:
        """Validate a command."""
        valid_commands = VALID_COMMANDS
        if child_id == SYSTEM_CHILD_ID:
            valid_commands = VALID_SYSTEM_COMMAND_TYPES

        if command not in valid_commands:
            raise InvalidMessageError(
                f"The command type must one of {set(valid_commands)} "
                f"when child id is {child_id}, got {command}.",
            )

    def validate_ack(self, ack: int) -> None:
        """Validate an ack."""
        if ack not in (0, 1):
            raise InvalidMessageError(f"The ack must be either 0 or 1, got {ack}.")

    def validate_message_type(self, message_type: int, command: int) -> None:
        """Validate a message type."""
        valid_message_types = self.protocol.get_message_types(command)

        if message_type not in valid_message_types:
            raise InvalidMessageError(
                f"The message type must one of {set(valid_message_types)} "
                f"when command is {command}, got {message_type}.",
            )

    def validate_payload(self, payload: str) -> None:
        """Validate a payload.

        A line break ends the message on a serial or TCP connection.
        """
        if "\n" in payload or "\r" in payload:
            raise InvalidMessageError(
                f"The payload must not have a line break, got {payload!r}."
            )

    def validate_stream_payload(self, payload: str) -> None:
        """Validate a stream payload, which is bytes as a hex string.

        The gateway does not check it. It writes outside its buffer if the payload is
        too long, and it can do so if a digit is missing.
        """
        try:
            size = len(binascii.unhexlify(payload))
        except ValueError as err:
            raise InvalidMessageError(
                f"A stream payload must have two hex digits for each byte, "
                f"got {payload!r}."
            ) from err

        if size > MAX_PAYLOAD_SIZE:
            raise InvalidMessageError(
                f"A stream payload must have at most {MAX_PAYLOAD_SIZE} bytes, "
                f"got {size}."
            )
