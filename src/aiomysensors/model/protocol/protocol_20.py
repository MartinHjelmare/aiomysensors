"""Provide the message handler for MySensors version 2.0."""

from __future__ import annotations

import time

from aiomysensors.exceptions import MissingNodeError
from aiomysensors.model.const import SYSTEM_CHILD_ID, Command, Internal
from aiomysensors.model.message import Message

from .message_handler import MessageHandler
from .protocol_14 import IncomingMessageHandler as IncomingMessageHandler14

# Seconds to wait before a node is asked again to present itself.
PRESENTATION_REQUEST_INTERVAL = 60


class IncomingMessageHandler(IncomingMessageHandler14):
    """Represent a message handler."""

    def _get_internal_handlers(self) -> dict[int, MessageHandler]:
        """Return the handler for each internal message type."""
        return super()._get_internal_handlers() | {
            Internal.I_GATEWAY_READY: self.handle_i_gateway_ready,
            Internal.I_DISCOVER_RESPONSE: self.handle_i_discover_response,
            Internal.I_HEARTBEAT_RESPONSE: self.handle_i_heartbeat_response,
        }

    async def _handle_missing_node_child(self, message: Message) -> None:
        """Request a presentation from a node that is not known or misses a child."""
        update = self._gateway.firmware_updates.get(message.node_id)
        if update and update.is_active:
            # A presentation stops the firmware transfer.
            return

        # Limit the presentation requests to avoid spamming the gateway.
        presentation_requests = self._message_buffer.presentation_requests
        last_request = presentation_requests.get(message.node_id)
        now = time.monotonic()
        if last_request is None or now - last_request >= PRESENTATION_REQUEST_INTERVAL:
            presentation_message = Message(
                node_id=message.node_id,
                child_id=SYSTEM_CHILD_ID,
                command=Command.internal,
                message_type=Internal.I_PRESENTATION,
            )
            await self._write(presentation_message)
            presentation_requests[message.node_id] = now

    async def _handle_sleep_buffer(self, message: Message) -> None:
        """Process the sleep buffer and send it to the woken node."""
        sleep_messages = self._message_buffer.sleep_messages
        node_keys = [key for key in sleep_messages if key[0] == message.node_id]
        # The node restarts at once and does not read the messages after a restart.
        node_keys.sort(key=lambda key: key[2:] == (Command.internal, Internal.I_REBOOT))
        for key in node_keys:
            # During a write, a new message can replace the message in the buffer,
            # and the node or child can be removed with its messages.
            if (buffer_message := sleep_messages.get(key)) is None:
                continue
            await self._write(buffer_message)
            if sleep_messages.get(key) is buffer_message:
                sleep_messages.pop(key)

    async def handle_i_gateway_ready(self, message: Message) -> None:
        """Process an internal gateway ready message."""
        discover_message = Message(
            node_id=255,
            child_id=message.child_id,
            command=message.command,
            message_type=Internal.I_DISCOVER_REQUEST,
        )
        await self._write(discover_message)

    async def handle_i_discover_response(self, message: Message) -> None:
        """Process an internal discover response message."""
        if message.node_id not in self._gateway.nodes:
            raise MissingNodeError(message.node_id)

    async def handle_i_heartbeat_response(self, message: Message) -> None:
        """Process an internal heartbeat response message."""
        if message.node_id not in self._gateway.nodes:
            raise MissingNodeError(message.node_id)

        node = self._gateway.nodes[message.node_id]
        node.sleeping = True

        await self._handle_sleep_buffer(message)
