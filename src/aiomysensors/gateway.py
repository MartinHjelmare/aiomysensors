"""Provide a gateway."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
import logging
from types import TracebackType
from typing import Self

from .model.message import Message, MessageSchema
from .model.node import Node
from .model.protocol import (
    DEFAULT_PROTOCOL_VERSION,
    ProtocolType,
    get_protocol,
)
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
        protocol = self._protocol = get_protocol(
            self.config.protocol_version or DEFAULT_PROTOCOL_VERSION
        )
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
        """Return the version that the gateway reported, or None before that."""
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

    async def __aenter__(self) -> Self:
        """Connect to the transport."""
        if self.persistence:
            await self.persistence.load()
        await self.transport.connect()
        try:
            # The version can change while the gateway is disconnected.
            await self._incoming_message_handler.request_protocol_version()
        except BaseException:
            # The exit method is not called when the enter method fails.
            await self.transport.disconnect()
            raise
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
    """Represent the gateway config.

    protocol_version is used until the gateway reports its own version.
    """

    metric: bool = True
    persistence_file: str | None = None
    protocol_version: str | None = None


@dataclass
class MessageBuffer:
    """Represent a message buffer.

    presentation_requests holds the time of the last presentation request to a node.
    sleep_messages holds the messages that wait for a sleeping node to wake up.
    """

    presentation_requests: dict[int, float] = field(default_factory=dict)
    sleep_messages: dict[tuple[int, int, int, int], Message] = field(
        default_factory=dict
    )
