"""Provide a MySensors message abstraction.

Validation should be done on a protocol level, i.e. not with gateway state.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Self

from aiomysensors.exceptions import InvalidMessageError

from .const import BROADCAST_ID, SYSTEM_CHILD_ID

if TYPE_CHECKING:
    from .protocol import ProtocolType

DELIMITER = ";"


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
    def from_string(cls, value: str, validation_schema: MessageSchema) -> Self:
        """Create a message from a string."""
        # Only remove the line end. The payload can have spaces and delimiters.
        items = value.removesuffix("\n").removesuffix("\r").split(DELIMITER, 5)
        try:
            raw_node_id, raw_child_id, raw_command, raw_ack, raw_type, payload = items
        except ValueError as err:
            raise InvalidMessageError(
                f"Failed to parse string {value} to message: {err}"
            ) from err

        node_id = _to_int(raw_node_id, "node_id")
        child_id = _to_int(raw_child_id, "child_id")
        command = _to_int(raw_command, "command")
        ack = _to_int(raw_ack, "ack")
        message_type = _to_int(raw_type, "message")
        validation_schema.validate_node_id(node_id)
        validation_schema.validate_child_id(child_id, command, message_type)
        validation_schema.validate_ack(ack)
        return cls(node_id, child_id, command, 1 if ack else 0, message_type, payload)

    def to_string(self, validation_schema: MessageSchema) -> str:
        """Serialize the message."""
        validation_schema.validate_node_id(self.node_id)
        validation_schema.validate_child_id(
            self.child_id, self.command, self.message_type
        )
        validation_schema.validate_ack(self.ack)
        return (
            f"{self.node_id};{self.child_id};{self.command};"
            f"{self.ack};{self.message_type};{self.payload}\n"
        )


def _to_int(value: str, name: str) -> int:
    """Convert a message field to an integer."""
    try:
        return int(value)
    except ValueError as err:
        raise InvalidMessageError(f"The {name} type must be an integer.") from err


@dataclass
class MessageSchema:
    """Represent the message validation schema."""

    protocol: ProtocolType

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

        if (
            command == self.protocol.INTERNAL_COMMAND_TYPE
            and message_type in self.protocol.NODE_ID_REQUEST_TYPES
        ):
            return

        if command in self.protocol.STRICT_SYSTEM_COMMAND_TYPES:
            valid_child_id = SYSTEM_CHILD_ID
            error = (
                f"When message command is {command}, child_id must be {SYSTEM_CHILD_ID}"
            )

            if child_id != valid_child_id:
                raise InvalidMessageError(error)

    def validate_command(self, command: int, child_id: int) -> None:
        """Validate a command."""
        command_type = self.protocol.Command

        valid_commands = {member.value for member in tuple(command_type)}
        if child_id == SYSTEM_CHILD_ID:
            valid_commands = self.protocol.VALID_SYSTEM_COMMAND_TYPES

        if command not in valid_commands:
            raise InvalidMessageError(
                f"The command type must one of {valid_commands} "
                f"when child id is {child_id}, got {command}.",
            )

    def validate_ack(self, ack: int) -> None:
        """Validate an ack."""
        if ack not in (0, 1):
            raise InvalidMessageError(f"The ack must be either 0 or 1, got {ack}.")

    def validate_message_type(self, message_type: int, command: int) -> None:
        """Validate a message type."""
        valid_message_types = self.protocol.VALID_COMMAND_TYPES[command]

        if message_type not in valid_message_types:
            raise InvalidMessageError(
                f"The message type must one of {valid_message_types} "
                f"when command is {command}, got {message_type}.",
            )
