"""Provide common message handlers for the MySensors protocol."""

from __future__ import annotations

from abc import abstractmethod
from collections.abc import Callable, Coroutine
import logging
from typing import TYPE_CHECKING, Any

from aiomysensors.model.const import Command

if TYPE_CHECKING:
    from aiomysensors.gateway import Gateway, MessageBuffer
    from aiomysensors.model.message import Message, MessageSchema

LOGGER = logging.getLogger(__package__)


class MessageHandlerBase:
    """Represent a base class for message handlers."""

    def __init__(
        self,
        gateway: Gateway,
        message_buffer: MessageBuffer,
        message_schema: MessageSchema,
    ) -> None:
        """Initialize the message handler base class."""
        self._gateway = gateway
        self._message_buffer = message_buffer
        self._message_schema = message_schema

    def get_message_handler(
        self,
        message: Message,
    ) -> Callable[[Message], Coroutine[Any, Any, Message]]:
        """Return the message handler for the command of the message."""
        command = Command(message.command)
        message_handler: Callable[
            [Message],
            Coroutine[Any, Any, Message],
        ] = getattr(self, f"handle_{command.name}")
        return message_handler

    async def _write(self, message: Message) -> None:
        """Write a message to the transport, also when the node is sleeping."""
        LOGGER.debug("Sending: %s", message)
        await self._gateway.transport.write(message.to_string(self._message_schema))


class IncomingMessageHandlerBase(MessageHandlerBase):
    """Represent a handler for incoming messages."""

    @abstractmethod
    async def request_protocol_version(self) -> None:
        """Request the protocol version from the gateway."""

    @abstractmethod
    async def handle_presentation(
        self,
        message: Message,
    ) -> Message:
        """Process a presentation message."""

    @abstractmethod
    async def handle_set(
        self,
        message: Message,
    ) -> Message:
        """Process a set message."""

    @abstractmethod
    async def handle_req(
        self,
        message: Message,
    ) -> Message:
        """Process a req message."""

    @abstractmethod
    async def handle_internal(
        self,
        message: Message,
    ) -> Message:
        """Process an internal message."""

    @abstractmethod
    async def handle_stream(
        self,
        message: Message,
    ) -> Message:
        """Process a stream message."""
