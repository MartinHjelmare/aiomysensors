"""Provide a gateway."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
import logging
from types import TracebackType
from typing import Self

from .exceptions import (
    FirmwareError,
    InvalidMessageError,
    MissingChildError,
    MissingNodeError,
    TooManyNodesError,
    TransportReadError,
)
from .model.const import (
    GATEWAY_NODE_ID,
    MAX_NODE_ID,
    SYSTEM_CHILD_ID,
    Command,
    Internal,
)
from .model.firmware import Firmware, FirmwareUpdate
from .model.message import Message, MessageSchema
from .model.node import Node
from .model.protocol import (
    DEFAULT_PROTOCOL_VERSION,
    ProtocolSpec,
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
        self.firmware_updates: dict[int, FirmwareUpdate] = {}
        self.persistence: Persistence | None = None
        if self.config.persistence_file:
            self.persistence = Persistence(self.nodes, self.config.persistence_file)
        self.transport = transport
        self._message_buffer = MessageBuffer()
        self._set_protocol(
            get_protocol(self.config.protocol_version or DEFAULT_PROTOCOL_VERSION)
        )
        self._protocol_version: str | None = None
        self._persistence_loaded = False

    @property
    def protocol(self) -> ProtocolSpec:
        """Return the specification of the protocol version in use."""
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
        # The version is reported on each connect, most often with no change.
        if protocol is not self._protocol:
            self._set_protocol(protocol)

    def _set_protocol(self, protocol: ProtocolSpec) -> None:
        """Set the protocol, and the message schema and handler for it."""
        self._protocol = protocol
        self._message_schema = MessageSchema(protocol)
        self._incoming_message_handler = protocol.incoming_message_handler(
            self, self._message_buffer, self._message_schema
        )

    async def listen(self) -> AsyncGenerator[Message]:
        """Listen and yield a message.

        An error in one message is logged, and the next message is read.
        Listen only ends when the transport fails.
        """
        while True:
            try:
                message = await self.transport.read()
            except (InvalidMessageError, TransportReadError) as err:
                LOGGER.warning("%s", err)
                continue

            try:
                self._message_schema.validate(message)
                await self._incoming_message_handler.handle(message)
            except (MissingNodeError, MissingChildError) as err:
                LOGGER.debug("Skipped %s: %s", message, err)
                continue
            except (InvalidMessageError, TooManyNodesError) as err:
                LOGGER.warning("Skipped %s: %s", message, err)
                continue

            yield message

    async def send(self, message: Message) -> None:
        """Send a message.

        A message for a sleeping node is sent when the node wakes up.
        """
        # Validate first, to not keep an invalid message for a sleeping node.
        self._message_schema.validate_to_send(message)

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
        await self.transport.write(message)

    def remove_node(self, node_id: int) -> None:
        """Remove a node, its assigned firmware and the messages that wait for it.

        The node is added again if it presents itself again.
        Do not do this during a firmware transfer, see unassign_firmware.
        """
        if node_id not in self.nodes:
            raise MissingNodeError(node_id)
        del self.nodes[node_id]
        self._message_buffer.remove_messages(node_id)
        # Ask the node to present at once if it sends a message.
        self._message_buffer.presentation_requests.pop(node_id, None)
        # A new node can get the same id.
        self.unassign_firmware(node_id)

    def remove_child(self, node_id: int, child_id: int) -> None:
        """Remove a child, and the messages that wait for it.

        The child is added again if it presents itself again.
        """
        if node_id not in self.nodes:
            raise MissingNodeError(node_id)
        self.nodes[node_id].remove_child(child_id)
        self._message_buffer.remove_messages(node_id, child_id)

    def assign_firmware(self, node_id: int, firmware: Firmware) -> None:
        """Assign a firmware to a node, and replace another assigned firmware.

        The node does not need to be known. The node gets the firmware when it asks
        for it, which it does when it starts. A node that updates from the sketch
        also asks when it presents itself.
        The update is in firmware_updates, and it is not saved.
        Use another version for each new image. A node asks for a block by type and
        version, so it can get blocks of two images with the same version.
        The gateway itself can't be updated.
        """
        if not GATEWAY_NODE_ID < node_id <= MAX_NODE_ID:
            raise ValueError(
                f"The node_id must be between {GATEWAY_NODE_ID + 1} and "
                f"{MAX_NODE_ID}, got {node_id}."
            )
        update = self.firmware_updates.get(node_id)
        # Keep the state for the same firmware. It tells if a transfer stopped.
        if update is None or update.firmware != firmware:
            self.firmware_updates[node_id] = FirmwareUpdate(firmware)

    def unassign_firmware(self, node_id: int) -> None:
        """Stop to offer a firmware to a node.

        Do not do this during a transfer. The node gets no answer, and a node with
        MYSBootloader can then start a sketch that is only written in part.
        """
        self.firmware_updates.pop(node_id, None)

    async def request_firmware_update(self, node_id: int) -> None:
        """Restart a node, so that it asks for its assigned firmware.

        Nothing is sent during a transfer of this firmware, a restart would stop it.
        A node only restarts if its sketch runs and hears the message.
        """
        update = self.firmware_updates.get(node_id)
        if update is None:
            raise FirmwareError(f"No firmware is assigned to node {node_id}.")

        if update.is_active:
            LOGGER.debug("The firmware transfer to node %s has started", node_id)
            return

        await self.send(
            Message(
                node_id=node_id,
                child_id=SYSTEM_CHILD_ID,
                command=Command.internal,
                message_type=Internal.I_REBOOT,
            )
        )

    async def __aenter__(self) -> Self:
        """Connect to the transport.

        The persistence file is only loaded the first time, so the nodes are kept
        when the gateway connects again.
        """
        if self.persistence and not self._persistence_loaded:
            await self.persistence.load()
            self._persistence_loaded = True
        # A node that was asked to present on the old connection is asked again.
        self._message_buffer.presentation_requests.clear()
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

    def remove_messages(self, node_id: int, child_id: int | None = None) -> None:
        """Remove the messages that wait for a node, or for one child of it."""
        for key in list(self.sleep_messages):
            if key[0] == node_id and child_id in (None, key[1]):
                del self.sleep_messages[key]
