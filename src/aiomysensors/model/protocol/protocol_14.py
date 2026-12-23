"""Provide the message handler for MySensors version 1.4."""

from __future__ import annotations

import calendar
from collections.abc import Awaitable, Callable, Coroutine
import time
from typing import Any

from aiomysensors.exceptions import (
    InvalidMessageError,
    MissingChildError,
    MissingNodeError,
    TooManyNodesError,
)
from aiomysensors.model.const import (
    DEFAULT_PROTOCOL_VERSION,
    MAX_NODE_ID,
    SYSTEM_CHILD_ID,
    Command,
    Internal,
    Presentation,
    Stream,
)
from aiomysensors.model.message import Message
from aiomysensors.model.node import Node, clamp_battery_level

from .message_handler import IncomingMessageHandlerBase


def handle_missing_protocol_version[IncomingMessageHandlerT: IncomingMessageHandler](
    func: Callable[
        [IncomingMessageHandlerT, Message],
        Awaitable[Message],
    ],
) -> Callable[
    [IncomingMessageHandlerT, Message],
    Coroutine[Any, Any, Message],
]:
    """Handle a missing set protocol version."""

    async def wrapper(
        self: IncomingMessageHandlerT,
        message: Message,
    ) -> Message:
        """Wrap a message handler."""
        try:
            message = await func(self, message)
        finally:
            if self._gateway.protocol_version is None and (
                message.command != Command.internal
                or message.message_type
                not in (
                    Internal.I_LOG_MESSAGE,
                    Internal.I_GATEWAY_READY,
                    # Don't answer an invalid version with a new request,
                    # to avoid an endless loop.
                    Internal.I_VERSION,
                )
            ):
                await self.request_protocol_version()

        return message

    return wrapper


class IncomingMessageHandler(IncomingMessageHandlerBase):
    """Represent a handler for incoming messages."""

    async def request_protocol_version(self) -> None:
        """Request the protocol version from the gateway."""
        version_message = Message(
            child_id=SYSTEM_CHILD_ID,
            command=Command.internal,
            message_type=Internal.I_VERSION,
        )
        await self._write(version_message)

    async def _handle_message(
        self,
        message: Message,
        message_handler: Callable[[Message], Awaitable[Message]] | None,
    ) -> Message:
        """Handle a message."""
        if message_handler is None:
            # No special handling required.
            return message

        return await message_handler(message)

    @handle_missing_protocol_version
    async def handle_presentation(
        self,
        message: Message,
    ) -> Message:
        """Process a presentation message."""
        if message.child_id == SYSTEM_CHILD_ID:
            # this is a presentation of a node
            node = Node(
                node_id=message.node_id,
                node_type=message.message_type,
                protocol_version=message.payload,
            )
            if message.node_id == 0:
                # Set the gateway protocol version.
                # Do this first, to not add the node if the version is invalid.
                message = await self.handle_i_version(message)
            self._gateway.nodes[node.node_id] = node
            return message

        # this is a presentation of a child sensor
        if message.node_id not in self._gateway.nodes:
            raise MissingNodeError(message.node_id)

        self._gateway.nodes[message.node_id].add_child(
            message.child_id,
            message.message_type,
            description=message.payload,
        )

        return message

    @handle_missing_protocol_version
    async def handle_set(
        self,
        message: Message,
    ) -> Message:
        """Process a set message."""
        if message.node_id not in self._gateway.nodes:
            raise MissingNodeError(message.node_id)

        if message.child_id not in self._gateway.nodes[message.node_id].children:
            raise MissingChildError(message.node_id, message.child_id)

        child = self._gateway.nodes[message.node_id].children[message.child_id]

        valid_message_types = self._gateway.protocol.child_value_types.get(
            child.child_type
        )
        if valid_message_types and message.message_type not in valid_message_types:
            raise InvalidMessageError(
                f"Invalid message type {message.message_type} "
                f"for child type {child.child_type}, "
                f"expected one of {set(valid_message_types)}"
            )

        child.set_value(message.message_type, message.payload)

        # Check if reboot is true
        if self._gateway.nodes[message.node_id].reboot:
            # Send a reboot command.
            reboot_message = Message(
                node_id=message.node_id,
                child_id=SYSTEM_CHILD_ID,
                command=Command.internal,
                ack=0,
                message_type=Internal.I_REBOOT,
                payload="",
            )
            await self._write(reboot_message)

        return message

    @handle_missing_protocol_version
    async def handle_req(
        self,
        message: Message,
    ) -> Message:
        """Process a req message."""
        if message.node_id not in self._gateway.nodes:
            raise MissingNodeError(message.node_id)

        if message.child_id not in self._gateway.nodes[message.node_id].children:
            raise MissingChildError(message.node_id, message.child_id)

        value = (
            self._gateway.nodes[message.node_id]
            .children[message.child_id]
            .values.get(message.message_type)
        )

        if value is not None:
            set_message = Message(
                node_id=message.node_id,
                child_id=message.child_id,
                command=Command.set,
                message_type=message.message_type,
                payload=value,
            )
            await self._write(set_message)

        return message

    @handle_missing_protocol_version
    async def handle_internal(
        self,
        message: Message,
    ) -> Message:
        """Process an internal message."""
        internal = Internal(message.message_type)
        message_handler = getattr(self, f"handle_{internal.name.lower()}", None)

        return await self._handle_message(
            message,
            message_handler,
        )

    @handle_missing_protocol_version
    async def handle_stream(
        self,
        message: Message,
    ) -> Message:
        """Process a stream message."""
        if message.node_id not in self._gateway.nodes:
            raise MissingNodeError(message.node_id)

        stream = Stream(message.message_type)
        message_handler = getattr(self, f"handle_{stream.name.lower()}", None)

        return await self._handle_message(
            message,
            message_handler,
        )

    async def handle_i_version(
        self,
        message: Message,
    ) -> Message:
        """Process an internal version message."""
        try:
            self._gateway.protocol_version = message.payload
        except ValueError as err:
            raise InvalidMessageError(
                f"Invalid protocol version, got {message.payload!r}."
            ) from err

        return message

    async def handle_i_id_request(
        self,
        message: Message,
    ) -> Message:
        """Process an internal id request message."""
        next_id = max(self._gateway.nodes) + 1 if self._gateway.nodes else 1

        if next_id > MAX_NODE_ID:
            raise TooManyNodesError

        # Use temporary default values for the node until node sends presentation.
        self._gateway.nodes[next_id] = Node(
            node_id=next_id,
            node_type=Presentation.S_ARDUINO_NODE,
            protocol_version=DEFAULT_PROTOCOL_VERSION,
        )
        id_response_message = Message(
            node_id=message.node_id,
            child_id=message.child_id,
            command=message.command,
            message_type=Internal.I_ID_RESPONSE,
            payload=str(next_id),
        )
        await self._write(id_response_message)

        return message

    async def handle_i_config(
        self,
        message: Message,
    ) -> Message:
        """Process an internal config message."""
        config_message = Message(
            node_id=message.node_id,
            child_id=message.child_id,
            command=message.command,
            message_type=message.message_type,
            payload="M" if self._gateway.config.metric else "I",
        )
        await self._write(config_message)
        return message

    async def handle_i_time(
        self,
        message: Message,
    ) -> Message:
        """Process an internal time message."""
        time_message = Message(
            node_id=message.node_id,
            child_id=message.child_id,
            command=message.command,
            message_type=message.message_type,
            payload=str(calendar.timegm(time.localtime())),
        )
        await self._write(time_message)
        return message

    async def handle_i_battery_level(
        self,
        message: Message,
    ) -> Message:
        """Process an internal battery level message."""
        if message.node_id not in self._gateway.nodes:
            raise MissingNodeError(message.node_id)

        try:
            battery_level = round(float(message.payload))
        except (ValueError, OverflowError) as err:
            # Infinity raises OverflowError.
            raise InvalidMessageError(
                f"The battery level must be a number, got {message.payload!r}."
            ) from err

        self._gateway.nodes[message.node_id].battery_level = clamp_battery_level(
            battery_level
        )
        return message

    async def handle_i_sketch_name(
        self,
        message: Message,
    ) -> Message:
        """Process an internal sketch name message."""
        if message.node_id not in self._gateway.nodes:
            raise MissingNodeError(message.node_id)

        self._gateway.nodes[message.node_id].sketch_name = message.payload
        return message

    async def handle_i_sketch_version(
        self,
        message: Message,
    ) -> Message:
        """Process an internal sketch version message."""
        if message.node_id not in self._gateway.nodes:
            raise MissingNodeError(message.node_id)

        self._gateway.nodes[message.node_id].sketch_version = message.payload
        return message
