"""Provide the message handler for MySensors version 2.2."""

from __future__ import annotations

from aiomysensors.exceptions import MissingNodeError
from aiomysensors.model.const import Internal
from aiomysensors.model.message import Message

from .message_handler import MessageHandler
from .protocol_20 import IncomingMessageHandler as IncomingMessageHandler20


class IncomingMessageHandler(IncomingMessageHandler20):
    """Represent a message handler."""

    def _get_internal_handlers(self) -> dict[int, MessageHandler]:
        """Return the handler for each internal message type."""
        return super()._get_internal_handlers() | {
            Internal.I_PRE_SLEEP_NOTIFICATION: self.handle_i_pre_sleep_notification,
        }

    async def handle_i_heartbeat_response(self, message: Message) -> None:
        """Process an internal heartbeat response message."""
        if message.node_id not in self._gateway.nodes:
            raise MissingNodeError(message.node_id)

    async def handle_i_pre_sleep_notification(self, message: Message) -> None:
        """Process an internal pre sleep notification message."""
        if message.node_id not in self._gateway.nodes:
            raise MissingNodeError(message.node_id)

        node = self._gateway.nodes[message.node_id]
        node.sleeping = True

        await self._handle_sleep_buffer(message)
