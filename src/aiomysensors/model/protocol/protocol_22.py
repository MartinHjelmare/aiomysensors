"""Provide the message handler for MySensors version 2.2."""

from __future__ import annotations

from aiomysensors.exceptions import MissingNodeError
from aiomysensors.model.message import Message

from .protocol_20 import IncomingMessageHandler as IncomingMessageHandler20
from .protocol_20 import handle_missing_node_child


class IncomingMessageHandler(IncomingMessageHandler20):
    """Represent a message handler."""

    @handle_missing_node_child
    async def handle_i_heartbeat_response(
        self,
        message: Message,
    ) -> Message:
        """Process an internal heartbeat response message."""
        if message.node_id not in self._gateway.nodes:
            raise MissingNodeError(message.node_id)

        return message

    @handle_missing_node_child
    async def handle_i_pre_sleep_notification(
        self,
        message: Message,
    ) -> Message:
        """Process an internal pre sleep notification message."""
        if message.node_id not in self._gateway.nodes:
            raise MissingNodeError(message.node_id)

        node = self._gateway.nodes[message.node_id]
        node.sleeping = True

        return await self._handle_sleep_buffer(message)
