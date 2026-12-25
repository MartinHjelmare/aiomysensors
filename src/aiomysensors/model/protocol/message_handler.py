"""Provide common message handlers for the MySensors protocol."""

from __future__ import annotations

from abc import abstractmethod
from collections.abc import Awaitable, Callable
import logging
from typing import TYPE_CHECKING

from aiomysensors.exceptions import (
    AIOMySensorsError,
    MissingChildError,
    MissingNodeError,
    TransportError,
)
from aiomysensors.model.const import SYSTEM_CHILD_ID, Command, Internal
from aiomysensors.model.message import Message, MessageSchema

if TYPE_CHECKING:
    from aiomysensors.gateway import Gateway, MessageBuffer

LOGGER = logging.getLogger(__package__)

type MessageHandler = Callable[[Message], Awaitable[None]]

# Don't request the protocol version after these internal messages.
NO_VERSION_REQUEST_TYPES = frozenset(
    {
        Internal.I_LOG_MESSAGE,
        Internal.I_GATEWAY_READY,
        # Don't answer an invalid version with a new request,
        # to avoid an endless loop.
        Internal.I_VERSION,
    }
)


class IncomingMessageHandlerBase:
    """Represent a handler for incoming messages."""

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
        self._command_handlers: dict[int, MessageHandler] = {
            Command.presentation: self.handle_presentation,
            Command.set: self.handle_set,
            Command.req: self.handle_req,
            Command.internal: self.handle_internal,
            Command.stream: self.handle_stream,
        }
        self._internal_handlers = self._get_internal_handlers()
        self._stream_handlers = self._get_stream_handlers()

    def _get_internal_handlers(self) -> dict[int, MessageHandler]:
        """Return the handler for each internal message type.

        An internal message without a handler needs no special handling.
        """
        return {}

    def _get_stream_handlers(self) -> dict[int, MessageHandler]:
        """Return the handler for each stream message type.

        A stream message without a handler needs no special handling.
        """
        return {}

    async def handle(self, message: Message) -> None:
        """Process a message and send the answers to it."""
        try:
            await self._handle_command(message)
        except (MissingNodeError, MissingChildError):
            await self._handle_missing_node_child(message)
            raise

    async def _handle_command(self, message: Message) -> None:
        """Process a message, and request the protocol version if it is not known.

        The version is also requested after a message error.
        It is not requested after a transport error, a cancel or another
        exception that ends listen, so that listen ends without a new write.
        """
        try:
            await self._command_handlers[message.command](message)
        except TransportError:
            raise
        except AIOMySensorsError:
            await self._request_unknown_protocol_version(message)
            raise
        await self._request_unknown_protocol_version(message)

    async def _request_unknown_protocol_version(self, message: Message) -> None:
        """Request the protocol version after a message, if it is not known."""
        if self._gateway.protocol_version is None and (
            message.command != Command.internal
            or message.message_type not in NO_VERSION_REQUEST_TYPES
        ):
            await self.request_protocol_version()

    async def request_protocol_version(self) -> None:
        """Request the protocol version from the gateway."""
        version_message = Message(
            child_id=SYSTEM_CHILD_ID,
            command=Command.internal,
            message_type=Internal.I_VERSION,
        )
        await self._write(version_message)

    async def handle_internal(self, message: Message) -> None:
        """Process an internal message."""
        if message_handler := self._internal_handlers.get(message.message_type):
            await message_handler(message)

    @abstractmethod
    async def handle_presentation(self, message: Message) -> None:
        """Process a presentation message."""

    @abstractmethod
    async def handle_set(self, message: Message) -> None:
        """Process a set message."""

    @abstractmethod
    async def handle_req(self, message: Message) -> None:
        """Process a req message."""

    @abstractmethod
    async def handle_stream(self, message: Message) -> None:
        """Process a stream message."""

    async def _handle_missing_node_child(self, message: Message) -> None:
        """Handle a message from a node or child that is not known."""

    async def _write(self, message: Message) -> None:
        """Write a message to the transport, also when the node is sleeping."""
        LOGGER.debug("Sending: %s", message)
        self._message_schema.validate_to_send(message)
        await self._gateway.transport.write(message)
