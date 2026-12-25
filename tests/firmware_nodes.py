"""Provide fake nodes that update their firmware as the MySensors firmware does.

The nodes do not use the firmware code of the library.
"""

import struct

from aiomysensors.gateway import Gateway
from tests.common import MockTransport

BLOCK_SIZE = 16
OLD_FLASH = b"\x01" * 128
REBOOT = "1;255;3;0;13;\n"
type NodeConfig = tuple[int, int, int, int]  # type, version, blocks and crc


def calculate_crc(data: bytes) -> int:
    """Return the CRC-16 with the polynomial 0x8005, for the lowest bit first."""
    crc = 0xFFFF
    for byte in data:
        for position in range(8):
            bit = (byte >> position ^ crc >> 15) & 1
            crc = crc << 1 & 0xFFFF
            if bit:
                crc ^= 0x8005
    return int(f"{crc:016b}"[::-1], 2)


class FakeNode:
    """Represent node 1. The messages that it sends go to the mock transport."""

    bootloader = b""

    def __init__(self, transport: MockTransport) -> None:
        """Set up a node with an old firmware."""
        self.transport = transport
        self.flash = OLD_FLASH
        self.config: NodeConfig = (10, 1, 8, calculate_crc(OLD_FLASH))
        self.new_flash: dict[int, bytes] = {}
        self.block = 0

    def send(self, message_type: int, payload: bytes) -> None:
        """Send a stream message."""
        self.transport.messages.append(
            f"1;255;4;0;{message_type};{payload.hex().upper()}\n"
        )

    def start(self) -> None:
        """Start the node."""
        raise NotImplementedError

    def send_config_request(self) -> None:
        """Send the firmware that the node reports."""
        self.send(0, struct.pack("<4H", *self.config) + self.bootloader)

    def send_block_request(self) -> None:
        """Send a request for the next block. Call it again for a retry."""
        self.send(2, struct.pack("<3H", *self.config[:2], self.block - 1))

    def receive(self, line: str) -> None:
        """Process a message from the gateway."""
        if line == REBOOT:
            self.start()
            return
        node_id, child_id, command, ack, message_type, payload = line.strip().split(";")
        assert (node_id, child_id, command, ack) == ("1", "255", "4", "0")
        data = bytes.fromhex(payload)
        # A gateway has a buffer of 25 bytes for the data.
        assert len(data) <= 25
        if message_type == "1":
            self.receive_config(struct.unpack("<4H", data))
        else:
            assert message_type == "3"
            self.receive_block(*struct.unpack("<3H16s", data))

    def receive_config(self, config: NodeConfig) -> None:
        """Start an update if the offered firmware is another firmware."""
        if config == self.config:
            return
        self.config = config
        self.new_flash = {}
        self.block = config[2]
        self.send_block_request()

    def receive_block(
        self, firmware_type: int, version: int, block: int, data: bytes
    ) -> None:
        """Store a block and ask for the next one."""
        # The sketch only checks the block, so the gateway must send the right firmware.
        assert (firmware_type, version) == self.config[:2]
        if block != self.block - 1:
            # A node ignores a block that it did not ask for.
            return
        self.new_flash[block] = data
        self.block -= 1
        if self.block:
            self.send_block_request()
            return
        flash = b"".join(self.new_flash[index] for index in sorted(self.new_flash))
        assert calculate_crc(flash) == self.config[3]
        self.finish(flash)

    def finish(self, flash: bytes) -> None:
        """Install the new firmware and start again."""
        raise NotImplementedError


class BootloaderNode(FakeNode):
    """Represent a node with MYSBootloader 1.3, which updates before the sketch."""

    bootloader = b"\x01\x03"

    def receive(self, line: str) -> None:
        """Process a message. The bootloader ignores a restart during a transfer."""
        if line != REBOOT or not self.block:
            super().receive(line)

    def start(self) -> None:
        """Start the node. The bootloader calculates the crc of the flash."""
        self.block = 0
        self.config = (*self.config[:3], calculate_crc(self.flash))
        self.send_config_request()

    def give_up(self) -> None:
        """Start again after a block without an answer. The old sketch is gone."""
        self.flash = bytes(len(OLD_FLASH))
        self.start()

    def finish(self, flash: bytes) -> None:
        """Install the new firmware and start again."""
        self.flash = flash
        self.start()


class SketchNode(FakeNode):
    """Represent a node with DualOptiboot, which updates while the sketch runs."""

    bootloader = b"\x03\x00"
    has_external_flash = True

    def __init__(self, transport: MockTransport) -> None:
        """Set up a node with an old firmware."""
        super().__init__(transport)
        self.eeprom = self.config

    def start(self) -> None:
        """Start the node. The config in memory is read from EEPROM."""
        self.config = self.eeprom
        self.present()

    def receive_config(self, config: NodeConfig) -> None:
        """Start an update. An offer during a transfer is ignored."""
        if not self.block:
            super().receive_config(config)

    def send_block_request(self) -> None:
        """Send a request for the next block, if the node can store it."""
        if self.has_external_flash:
            super().send_block_request()

    def present(self) -> None:
        """Present the node, which stops a transfer."""
        self.block = 0
        self.send_config_request()
        self.transport.messages.append("1;255;0;0;17;2.3.2\n")

    def finish(self, flash: bytes) -> None:
        """Install the new firmware and start again."""
        self.flash = flash
        self.eeprom = self.config
        self.start()


async def run_node(gateway: Gateway, node: FakeNode, max_messages: int = 1000) -> None:
    """Exchange messages until the node waits, or up to a number of messages.

    The answer to the last message is not delivered when the number is reached.
    """
    listener = gateway.listen()
    transport = node.transport
    for count in range(1, max_messages + 1):
        if not transport.messages:
            return
        transport.writes.clear()
        await anext(listener)
        if count < max_messages:
            for line in transport.writes:
                node.receive(line)
