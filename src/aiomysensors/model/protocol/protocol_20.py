"""Provide the message handler for MySensors version 2.0."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Coroutine
from functools import wraps
import time
from typing import Any

from aiomysensors.exceptions import MissingChildError, MissingNodeError
from aiomysensors.model.const import SYSTEM_CHILD_ID, Command, Internal
from aiomysensors.model.message import Message

from .protocol_14 import IncomingMessageHandler as IncomingMessageHandler14

# Seconds to wait before a node is asked again to present itself.
PRESENTATION_REQUEST_INTERVAL = 60


def handle_missing_node_child[IncomingMessageHandlerT: IncomingMessageHandler](
    func: Callable[
        [IncomingMessageHandlerT, Message],
        Awaitable[Message],
    ],
) -> Callable[
    [IncomingMessageHandlerT, Message],
    Coroutine[Any, Any, Message],
]:
    """Handle a missing node or child."""

    @wraps(func)
    async def wrapper(
        self: IncomingMessageHandlerT,
        message: Message,
    ) -> Message:
        """Wrap a message handler."""
        try:
            message = await func(self, message)
        except (MissingNodeError, MissingChildError):
            # Limit the presentation requests to avoid spamming the gateway.
            presentation_requests = self._message_buffer.presentation_requests
            last_request = presentation_requests.get(message.node_id)
            now = time.monotonic()
            if (
                last_request is None
                or now - last_request >= PRESENTATION_REQUEST_INTERVAL
            ):
                presentation_message = Message(
                    node_id=message.node_id,
                    child_id=SYSTEM_CHILD_ID,
                    command=Command.internal,
                    message_type=Internal.I_PRESENTATION,
                )
                await self._write(presentation_message)
                presentation_requests[message.node_id] = now

            raise

        return message

    return wrapper


class IncomingMessageHandler(IncomingMessageHandler14):
    """Represent a message handler."""

    async def _handle_sleep_buffer(
        self,
        message: Message,
    ) -> Message:
        """Process the sleep buffer and send it to the woken node."""
        sleep_messages = self._message_buffer.sleep_messages
        node_keys = [key for key in sleep_messages if key[0] == message.node_id]
        for key in node_keys:
            # A new message can replace the message in the buffer during a write.
            buffer_message = sleep_messages[key]
            await self._write(buffer_message)
            if sleep_messages[key] is buffer_message:
                sleep_messages.pop(key)

        return message

    @handle_missing_node_child
    async def handle_presentation(
        self,
        message: Message,
    ) -> Message:
        """Process a presentation message."""
        return await super().handle_presentation(message)

    @handle_missing_node_child
    async def handle_set(
        self,
        message: Message,
    ) -> Message:
        """Process a set message."""
        return await super().handle_set(message)

    @handle_missing_node_child
    async def handle_req(
        self,
        message: Message,
    ) -> Message:
        """Process a req message."""
        return await super().handle_req(message)

    @handle_missing_node_child
    async def handle_stream(
        self,
        message: Message,
    ) -> Message:
        """Process a stream message."""
        return await super().handle_stream(message)

    @handle_missing_node_child
    async def handle_i_battery_level(
        self,
        message: Message,
    ) -> Message:
        """Process an internal battery level message."""
        return await super().handle_i_battery_level(message)

    @handle_missing_node_child
    async def handle_i_sketch_name(
        self,
        message: Message,
    ) -> Message:
        """Process an internal sketch name message."""
        return await super().handle_i_sketch_name(message)

    @handle_missing_node_child
    async def handle_i_sketch_version(
        self,
        message: Message,
    ) -> Message:
        """Process an internal sketch version message."""
        return await super().handle_i_sketch_version(message)

    async def handle_i_gateway_ready(
        self,
        message: Message,
    ) -> Message:
        """Process an internal gateway ready message."""
        discover_message = Message(
            node_id=255,
            child_id=message.child_id,
            command=message.command,
            message_type=Internal.I_DISCOVER_REQUEST,
        )
        await self._write(discover_message)
        return message

    @handle_missing_node_child
    async def handle_i_discover_response(
        self,
        message: Message,
    ) -> Message:
        """Process an internal discover response message."""
        if message.node_id not in self._gateway.nodes:
            raise MissingNodeError(message.node_id)

        return message

    @handle_missing_node_child
    async def handle_i_heartbeat_response(
        self,
        message: Message,
    ) -> Message:
        """Process an internal heartbeat response message."""
        if message.node_id not in self._gateway.nodes:
            raise MissingNodeError(message.node_id)

        node = self._gateway.nodes[message.node_id]
        node.sleeping = True

        return await self._handle_sleep_buffer(message)
