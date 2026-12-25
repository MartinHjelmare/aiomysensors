"""Provide the message handler for MySensors version 1.4."""

from __future__ import annotations

import calendar
import logging
import time

from aiomysensors.exceptions import (
    InvalidMessageError,
    MissingChildError,
    MissingNodeError,
    TooManyNodesError,
)
from aiomysensors.model.const import (
    DEFAULT_PROTOCOL_VERSION,
    GATEWAY_NODE_ID,
    MAX_NODE_ID,
    SYSTEM_CHILD_ID,
    Command,
    Internal,
    Presentation,
    Stream,
)
from aiomysensors.model.firmware import (
    FIRMWARE_BLOCK_SIZE,
    FirmwareBlockRequest,
    FirmwareBlockResponse,
    FirmwareConfigRequest,
    FirmwareConfigResponse,
)
from aiomysensors.model.message import Message
from aiomysensors.model.node import Node, clamp_battery_level

from .message_handler import IncomingMessageHandlerBase, MessageHandler

LOGGER = logging.getLogger(__package__)


class IncomingMessageHandler(IncomingMessageHandlerBase):
    """Represent a handler for incoming messages."""

    def _get_internal_handlers(self) -> dict[int, MessageHandler]:
        """Return the handler for each internal message type."""
        return super()._get_internal_handlers() | {
            Internal.I_VERSION: self.handle_i_version,
            Internal.I_ID_REQUEST: self.handle_i_id_request,
            Internal.I_CONFIG: self.handle_i_config,
            Internal.I_TIME: self.handle_i_time,
            Internal.I_BATTERY_LEVEL: self.handle_i_battery_level,
            Internal.I_SKETCH_NAME: self.handle_i_sketch_name,
            Internal.I_SKETCH_VERSION: self.handle_i_sketch_version,
        }

    def _get_stream_handlers(self) -> dict[int, MessageHandler]:
        """Return the handler for each stream message type."""
        return super()._get_stream_handlers() | {
            Stream.ST_FIRMWARE_CONFIG_REQUEST: self.handle_st_firmware_config_request,
            Stream.ST_FIRMWARE_REQUEST: self.handle_st_firmware_request,
        }

    async def handle_presentation(self, message: Message) -> None:
        """Process a presentation message.

        A node presents itself at each start, when it is asked to,
        and a gateway also at each connect. The data of a known node is kept,
        because a presentation can be incomplete and has no end.
        """
        if message.child_id == SYSTEM_CHILD_ID:
            # this is a presentation of a node
            if message.node_id == GATEWAY_NODE_ID:
                # Set the gateway protocol version.
                # Do this first, to not change the node if the version is invalid.
                await self.handle_i_version(message)
            if (node := self._gateway.nodes.get(message.node_id)) is None:
                self._gateway.nodes[message.node_id] = Node(
                    node_id=message.node_id,
                    node_type=message.message_type,
                    protocol_version=message.payload,
                )
                return
            node.node_type = message.message_type
            node.protocol_version = message.payload
            # The node is awake when it presents itself.
            node.sleeping = False
            return

        # this is a presentation of a child sensor
        if message.node_id not in self._gateway.nodes:
            raise MissingNodeError(message.node_id)

        node = self._gateway.nodes[message.node_id]
        child = node.children.get(message.child_id)
        if child is not None and child.child_type == message.message_type:
            # Keep the values. The values of another child type are not used.
            child.description = message.payload
            return

        node.add_child(
            message.child_id,
            message.message_type,
            description=message.payload,
        )

    async def handle_set(self, message: Message) -> None:
        """Process a set message."""
        if message.node_id not in self._gateway.nodes:
            raise MissingNodeError(message.node_id)

        if message.child_id not in self._gateway.nodes[message.node_id].children:
            raise MissingChildError(message.node_id, message.child_id)

        # The firmware can send each value type of the protocol version on each
        # child type, so the value type is not checked against the child type.
        child = self._gateway.nodes[message.node_id].children[message.child_id]
        child.set_value(message.message_type, message.payload)

    async def handle_req(self, message: Message) -> None:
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

    async def handle_stream(self, message: Message) -> None:
        """Process a stream message."""
        if message_handler := self._stream_handlers.get(message.message_type):
            await message_handler(message)
            return

        if message.node_id not in self._gateway.nodes:
            raise MissingNodeError(message.node_id)

    async def handle_st_firmware_config_request(self, message: Message) -> None:
        """Process a request for the firmware that the node should have.

        The node can be unknown. A bootloader does not present itself.
        """
        request = FirmwareConfigRequest.from_payload(message.payload)

        if node := self._gateway.nodes.get(message.node_id):
            node.firmware = request

        update = self._gateway.firmware_updates.get(message.node_id)
        if update is None:
            return

        if request.block_size not in (None, FIRMWARE_BLOCK_SIZE):
            LOGGER.warning(
                "Can't update the firmware of node %s: the block size %s "
                "is not supported",
                message.node_id,
                request.block_size,
            )
            return

        if not update.handle_config_request(request):
            LOGGER.warning(
                "The firmware transfer to node %s stopped before the end. "
                "Restart the node to try again",
                message.node_id,
            )
        elif update.is_active:
            # The node gets an offer. A restart that waits would stop the transfer.
            self._message_buffer.sleep_messages.pop(
                (
                    message.node_id,
                    SYSTEM_CHILD_ID,
                    Command.internal,
                    Internal.I_REBOOT,
                ),
                None,
            )

        # Also answer when the node has the firmware, the bootloader waits for it.
        await self._write_stream(
            message.node_id,
            Stream.ST_FIRMWARE_CONFIG_RESPONSE,
            FirmwareConfigResponse.from_firmware(update.firmware).to_payload(),
        )

    async def handle_st_firmware_request(self, message: Message) -> None:
        """Process a request for a block of the assigned firmware."""
        request = FirmwareBlockRequest.from_payload(message.payload)
        update = self._gateway.firmware_updates.get(message.node_id)

        if (
            update is None
            or request.firmware_type != update.firmware.firmware_type
            or request.version != update.firmware.version
            or request.block >= update.firmware.blocks
        ):
            LOGGER.debug(
                "Node %s asked for a firmware block that is not assigned: %s",
                message.node_id,
                request,
            )
            return

        update.handle_block_request(request.block)
        await self._write_stream(
            message.node_id,
            Stream.ST_FIRMWARE_RESPONSE,
            FirmwareBlockResponse(
                request.firmware_type,
                request.version,
                request.block,
                update.firmware.get_block(request.block),
            ).to_payload(),
        )

    async def _write_stream(
        self, node_id: int, message_type: Stream, payload: str
    ) -> None:
        """Write a stream message to a node."""
        await self._write(
            Message(
                node_id=node_id,
                child_id=SYSTEM_CHILD_ID,
                command=Command.stream,
                message_type=message_type,
                payload=payload,
            )
        )

    async def handle_i_version(self, message: Message) -> None:
        """Process an internal version message."""
        if message.node_id != GATEWAY_NODE_ID:
            return

        try:
            self._gateway.protocol_version = message.payload
        except ValueError as err:
            raise InvalidMessageError(
                f"Invalid protocol version, got {message.payload!r}."
            ) from err

    async def handle_i_id_request(self, message: Message) -> None:
        """Process an internal id request message."""
        nodes = self._gateway.nodes
        # Use an id above the known ids if possible. A lower free id can belong
        # to a node that was removed, or that has not sent a message yet.
        next_id = max(nodes, default=GATEWAY_NODE_ID) + 1

        if next_id > MAX_NODE_ID:
            free_ids = (
                node_id for node_id in range(1, MAX_NODE_ID + 1) if node_id not in nodes
            )
            next_id = next(free_ids, 0)
            if not next_id:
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

    async def handle_i_config(self, message: Message) -> None:
        """Process an internal config message."""
        config_message = Message(
            node_id=message.node_id,
            child_id=message.child_id,
            command=message.command,
            message_type=message.message_type,
            payload="M" if self._gateway.config.metric else "I",
        )
        await self._write(config_message)

    async def handle_i_time(self, message: Message) -> None:
        """Process an internal time message."""
        time_message = Message(
            node_id=message.node_id,
            child_id=message.child_id,
            command=message.command,
            message_type=message.message_type,
            payload=str(calendar.timegm(time.localtime())),
        )
        await self._write(time_message)

    async def handle_i_battery_level(self, message: Message) -> None:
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

    async def handle_i_sketch_name(self, message: Message) -> None:
        """Process an internal sketch name message."""
        if message.node_id not in self._gateway.nodes:
            raise MissingNodeError(message.node_id)

        self._gateway.nodes[message.node_id].sketch_name = message.payload

    async def handle_i_sketch_version(self, message: Message) -> None:
        """Process an internal sketch version message."""
        if message.node_id not in self._gateway.nodes:
            raise MissingNodeError(message.node_id)

        self._gateway.nodes[message.node_id].sketch_version = message.payload
