"""Provide a gateway."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
import logging
from types import TracebackType
from typing import Self

from .exceptions import MissingChildError, MissingNodeError
from .model.message import Message, MessageSchema
from .model.node import Node
from .model.protocol import (
    DEFAULT_PROTOCOL_VERSION,
    ProtocolType,
    get_protocol,
)
from .model.protocol.protocol_14 import Command
from .persistence import Persistence
from .transport import Transport

LOGGER = logging.getLogger(__package__)


class Gateway:
    """Represent a MySensors gateway."""

    def __init__(self, transport: Transport, config: Config | None = None) -> None:
        """Set up gateway."""
        self.config = config or Config()
        self.nodes: dict[int, Node] = {}
        self.persistence: Persistence | None = None
        if self.config.persistence_file:
            self.persistence = Persistence(self.nodes, self.config.persistence_file)
        self.transport = transport
        protocol = self._protocol = get_protocol(DEFAULT_PROTOCOL_VERSION)
        message_buffer = self._message_buffer = MessageBuffer()
        message_schema = self._message_schema = MessageSchema(protocol)
        self._incoming_message_handler = protocol.IncomingMessageHandler(
            self, message_buffer, message_schema
        )
        self._protocol_version: str | None = None

    @property
    def protocol(self) -> ProtocolType:
        """Return the correct protocol."""
        return self._protocol

    @property
    def protocol_version(self) -> str | None:
        """Return the protocol version."""
        return self._protocol_version

    @protocol_version.setter
    def protocol_version(self, value: str) -> None:
        """Set the protocol version."""
        # Get the protocol first, to not change any state if the version is invalid.
        protocol = get_protocol(value)
        self._protocol_version = value
        self._protocol = protocol
        message_schema = self._message_schema = MessageSchema(protocol)
        self._incoming_message_handler = protocol.IncomingMessageHandler(
            self, self._message_buffer, message_schema
        )

    async def listen(self) -> AsyncGenerator[Message]:
        """Listen and yield a message."""
        while True:
            decoded_message = await self.transport.read()
            message = Message.from_string(decoded_message, self._message_schema)
            message_handler = self._incoming_message_handler.get_message_handler(
                self.protocol, message
            )
            message = await message_handler(message)

            yield message

    async def send(self, message: Message) -> None:
        """Send a message.

        A message for a sleeping node is sent when the node wakes up.
        """
        # Validate first, to not keep an invalid message for a sleeping node.
        decoded_message = message.to_string(self._message_schema)

        sleep_messages = self._message_buffer.sleep_messages
        key = (
            message.node_id,
            message.child_id,
            message.command,
            message.message_type,
        )
        node = self.nodes.get(message.node_id)
        if node and node.sleeping:
            LOGGER.debug("Waiting for the node to wake up to send: %s", message)
            sleep_messages[key] = message
            return

        # An old message can wait if the node was sleeping before it restarted.
        sleep_messages.pop(key, None)

        LOGGER.debug("Sending: %s", message)
        await self.transport.write(decoded_message)

    async def set_child_value(
        self,
        node_id: int,
        child_id: int,
        value_type: int,
        value: str,
        *,
        ack: bool = False,
    ) -> None:
        """Send a new value to a child.

        The stored value of the child does not change until the node reports the value
        or, if ack is set, sends the message back.
        """
        if node_id not in self.nodes:
            raise MissingNodeError(node_id)

        children = self.nodes[node_id].children
        if child_id not in children:
            raise MissingChildError(node_id, child_id)

        self._message_schema.validate_value_type(
            value_type, child_type=children[child_id].child_type
        )

        await self.send(
            Message(
                node_id=node_id,
                child_id=child_id,
                command=Command.set,
                ack=1 if ack else 0,
                message_type=value_type,
                payload=value,
            )
        )

    async def __aenter__(self) -> Self:
        """Connect to the transport."""
        if self.persistence:
            await self.persistence.load()
        await self.transport.connect()
        if self.persistence:
            await self.persistence.start()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Disconnect from the transport."""
        try:
            await self.transport.disconnect()
        finally:
            if self.persistence:
                await self.persistence.stop()


@dataclass
class Config:
    """Represent the gateway config."""

    metric: bool = True
    persistence_file: str | None = None


@dataclass
class MessageBuffer:
    """Represent a message buffer.

    internal_messages holds the presentation requests that were sent to missing nodes.
    sleep_messages holds the messages that wait for a sleeping node to wake up.
    """

    internal_messages: dict[tuple[int, int, int], Message] = field(default_factory=dict)
    sleep_messages: dict[tuple[int, int, int, int], Message] = field(
        default_factory=dict
    )
