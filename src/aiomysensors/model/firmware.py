"""Provide a MySensors firmware image and the payloads of the firmware messages.

The payload of a firmware message is a little endian struct, sent as a hex string.
"""

from __future__ import annotations

import binascii
from dataclasses import astuple, dataclass, field
from enum import StrEnum
from struct import Struct
import time
from typing import Any, ClassVar, Self

from aiomysensors.exceptions import FirmwareError, InvalidMessageError

FIRMWARE_BLOCK_SIZE = 16
# The flash of a node is written in pages. This is the page size of an ATmega328.
FIRMWARE_PAGE_SIZE = 128
MAX_UINT16 = 0xFFFF
# The number of blocks is a 16 bit field in the firmware messages.
# Round down to a full page.
MAX_FIRMWARE_SIZE = (
    MAX_UINT16 * FIRMWARE_BLOCK_SIZE // FIRMWARE_PAGE_SIZE * FIRMWARE_PAGE_SIZE
)

ERASED_FLASH = b"\xff"

# Seconds without a block request until a transfer is seen as stopped.
# A node asks again for a block for up to 8 seconds before it gives up.
FIRMWARE_TRANSFER_TIMEOUT = 10

# The major version that MYSBootloader reports. A sketch reports 3.
MYSBOOTLOADER_MAJOR = 1

# Intel HEX record types.
HEX_DATA = 0
HEX_END_OF_FILE = 1
HEX_SEGMENT_ADDRESS = 2
HEX_START_SEGMENT = 3
HEX_LINEAR_ADDRESS = 4
HEX_START_LINEAR = 5
# The data length of each record type that is supported. None is any length.
HEX_DATA_LENGTHS = {
    HEX_DATA: None,
    HEX_END_OF_FILE: 0,
    HEX_SEGMENT_ADDRESS: 2,
    HEX_START_SEGMENT: 4,
    HEX_LINEAR_ADDRESS: 2,
    HEX_START_LINEAR: 4,
}
# The number of bits to shift the data of an address record to get the address.
HEX_ADDRESS_SHIFTS = {HEX_SEGMENT_ADDRESS: 4, HEX_LINEAR_ADDRESS: 16}


@dataclass(frozen=True, slots=True)
class Firmware:
    """Represent a firmware image.

    Create it with from_bytes or from_hex.
    The firmware type and version are numbers that the application chooses.
    A node installs a firmware when its type, version, blocks or crc is different
    from what the node has. The version is not ordered.
    The flash size of the node is not known, so it is not checked.
    An AVR node can't install 64 KB or more, and MYSBootloader ignores a firmware
    of 1920 blocks or more.
    Only nodes that use a block size of 16 bytes are supported.
    """

    firmware_type: int
    version: int
    data: bytes = field(repr=False)
    crc: int

    @property
    def blocks(self) -> int:
        """Return the number of blocks."""
        return len(self.data) // FIRMWARE_BLOCK_SIZE

    @classmethod
    def from_bytes(cls, data: bytes, *, firmware_type: int, version: int) -> Self:
        """Create a firmware from a binary image that starts at address 0.

        The image is padded to a full flash page.
        Raise FirmwareError if the firmware is not valid.
        """
        for name, value in (("type", firmware_type), ("version", version)):
            if not 0 <= value <= MAX_UINT16:
                raise FirmwareError(
                    f"The firmware {name} must be between 0 and {MAX_UINT16}, "
                    f"got {value}."
                )

        if not data:
            raise FirmwareError("The firmware has no data.")

        padding = -len(data) % FIRMWARE_PAGE_SIZE
        image = bytes(data) + ERASED_FLASH * padding

        if len(image) > MAX_FIRMWARE_SIZE:
            raise FirmwareError(
                f"The firmware must not be larger than {MAX_FIRMWARE_SIZE} bytes, "
                f"got {len(image)}."
            )

        return cls(firmware_type, version, image, _crc16(image))

    @classmethod
    def from_hex(cls, text: str, *, firmware_type: int, version: int) -> Self:
        """Create a firmware from the text of an Intel HEX file.

        The file must have data at address 0. A gap is filled as erased flash.
        The file must not include the bootloader of the node.
        Raise FirmwareError if the firmware is not valid.
        """
        return cls.from_bytes(
            _parse_intel_hex(text), firmware_type=firmware_type, version=version
        )

    def get_block(self, index: int) -> bytes:
        """Return the data of a block.

        Raise IndexError if the block is not in the firmware.
        """
        if not 0 <= index < self.blocks:
            raise IndexError(
                f"The block must be between 0 and {self.blocks - 1}, got {index}."
            )
        start = index * FIRMWARE_BLOCK_SIZE
        return self.data[start : start + FIRMWARE_BLOCK_SIZE]


@dataclass(frozen=True, slots=True)
class FirmwareConfigRequest:
    """Represent the payload of a firmware config request from a node.

    It holds the firmware that the node reports. After a failed update a node can
    report the new firmware until it restarts, although it runs the old firmware.
    The last four fields are only sent with version 3.1 of the firmware protocol.
    """

    _short: ClassVar[Struct] = Struct("<5H")
    _long: ClassVar[Struct] = Struct("<5H2BHI")

    firmware_type: int
    version: int
    blocks: int
    crc: int
    bootloader_version: int
    block_size: int | None = None
    image_committed: int | None = None
    image_revision: int | None = None
    image_build_number: int | None = None

    @property
    def bootloader_major(self) -> int:
        """Return the major version of the bootloader."""
        return self.bootloader_version & 0xFF

    @property
    def bootloader_minor(self) -> int:
        """Return the minor version of the bootloader."""
        return self.bootloader_version >> 8

    @classmethod
    def from_payload(cls, payload: str) -> Self:
        """Create the request from a message payload.

        Raise InvalidMessageError if the payload is not valid.
        """
        return cls(*_unpack(payload, cls._short, cls._long))

    def to_payload(self) -> str:
        """Return the message payload."""
        fields = astuple(self)
        if self.block_size is None:
            return _pack(self._short, *fields[:5])
        return _pack(self._long, *fields)


@dataclass(frozen=True, slots=True)
class FirmwareConfigResponse:
    """Represent the payload of a firmware config response to a node.

    It holds the firmware that the node should have.
    """

    _layout: ClassVar[Struct] = Struct("<4H")

    firmware_type: int
    version: int
    blocks: int
    crc: int

    @classmethod
    def from_firmware(cls, firmware: Firmware) -> Self:
        """Create the response from a firmware."""
        return cls(
            firmware.firmware_type, firmware.version, firmware.blocks, firmware.crc
        )

    @classmethod
    def from_payload(cls, payload: str) -> Self:
        """Create the response from a message payload.

        Raise InvalidMessageError if the payload is not valid.
        """
        return cls(*_unpack(payload, cls._layout))

    def to_payload(self) -> str:
        """Return the message payload."""
        return _pack(self._layout, *astuple(self))


@dataclass(frozen=True, slots=True)
class FirmwareBlockRequest:
    """Represent the payload of a firmware block request from a node."""

    _layout: ClassVar[Struct] = Struct("<3H")

    firmware_type: int
    version: int
    block: int

    @classmethod
    def from_payload(cls, payload: str) -> Self:
        """Create the request from a message payload.

        Raise InvalidMessageError if the payload is not valid.
        """
        return cls(*_unpack(payload, cls._layout))

    def to_payload(self) -> str:
        """Return the message payload."""
        return _pack(self._layout, *astuple(self))


@dataclass(frozen=True, slots=True)
class FirmwareBlockResponse:
    """Represent the payload of a firmware block response to a node."""

    _layout: ClassVar[Struct] = Struct(f"<3H{FIRMWARE_BLOCK_SIZE}s")

    firmware_type: int
    version: int
    block: int
    data: bytes

    @classmethod
    def from_payload(cls, payload: str) -> Self:
        """Create the response from a message payload.

        Raise InvalidMessageError if the payload is not valid.
        """
        return cls(*_unpack(payload, cls._layout))

    def to_payload(self) -> str:
        """Return the message payload.

        Raise ValueError if the data is not a full block.
        """
        # Struct pads or cuts data of another length without an error.
        if len(self.data) != FIRMWARE_BLOCK_SIZE:
            raise ValueError(
                f"The block data must be {FIRMWARE_BLOCK_SIZE} bytes, "
                f"got {len(self.data)}."
            )
        return _pack(self._layout, *astuple(self))


class FirmwareUpdateState(StrEnum):
    """Represent the state of a firmware update."""

    ASSIGNED = "assigned"
    TRANSFERRING = "transferring"
    INSTALLED = "installed"


@dataclass
class FirmwareUpdate:
    """Represent a firmware that is assigned to a node.

    The state follows from the messages of the node. There is no error state,
    because a node does not report an error.
    block is the last block that the node asked for, or the number of blocks when
    the firmware was offered. A node asks for the last block of the firmware first,
    and for block 0 at the end.
    """

    firmware: Firmware
    state: FirmwareUpdateState = FirmwareUpdateState.ASSIGNED
    block: int | None = None
    last_answer: float | None = None

    @property
    def progress(self) -> float:
        """Return the part of the blocks that the node asked for, from 0 to 1."""
        if self.state is FirmwareUpdateState.INSTALLED:
            return 1.0
        if self.state is FirmwareUpdateState.TRANSFERRING and self.block is not None:
            return 1 - self.block / self.firmware.blocks
        return 0.0

    @property
    def is_active(self) -> bool:
        """Return True if the node got an offer or a block in the last seconds."""
        return (
            self.last_answer is not None
            and time.monotonic() - self.last_answer < FIRMWARE_TRANSFER_TIMEOUT
        )

    def handle_block_request(self, block: int) -> None:
        """Update the state after a block request from the node."""
        self.state = FirmwareUpdateState.TRANSFERRING
        self.block = block
        self.last_answer = time.monotonic()

    def handle_config_request(self, request: FirmwareConfigRequest) -> bool:
        """Update the state after a config request from the node.

        Return False if the node reports the firmware but can't have it.
        """
        if (
            request.firmware_type,
            request.version,
            request.blocks,
            request.crc,
        ) != astuple(FirmwareConfigResponse.from_firmware(self.firmware)):
            # The node gets the firmware as an offer.
            self.state = FirmwareUpdateState.ASSIGNED
            self.block = self.firmware.blocks
            self.last_answer = time.monotonic()
            return True

        # The node does not ask for a block when it reports the firmware.
        self.last_answer = None

        # A sketch reports the firmware from the moment that it was offered, also
        # when the transfer stops. After a restart it reports what it has.
        # MYSBootloader always reports the crc of the flash.
        if self.block and request.bootloader_major != MYSBOOTLOADER_MAJOR:
            self.state = FirmwareUpdateState.ASSIGNED
            return False

        self.state = FirmwareUpdateState.INSTALLED
        return True


def _pack(layout: Struct, *fields: int | bytes) -> str:
    """Return the hex string of the fields."""
    return layout.pack(*fields).hex().upper()


def _unpack(payload: str, *layouts: Struct) -> tuple[Any, ...]:
    """Return the fields of a hex string, with the layout that has its length."""
    try:
        data = binascii.unhexlify(payload)
    except ValueError as err:
        raise InvalidMessageError(
            f"The firmware payload must be a hex string, got {payload!r}."
        ) from err

    for layout in layouts:
        if len(data) == layout.size:
            return layout.unpack(data)

    sizes = " or ".join(str(layout.size) for layout in layouts)
    raise InvalidMessageError(
        f"The firmware payload must be {sizes} bytes, got {len(data)}."
    )


def _crc16(data: bytes) -> int:
    """Return the CRC-16/MODBUS of the data, as the node calculates it."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def _parse_intel_hex(text: str) -> bytes:
    """Return the binary image of an Intel HEX text."""
    image = bytearray()
    data_records = sorted(_read_hex_data(text))
    # A node starts the firmware at address 0.
    if data_records and data_records[0][0] != 0:
        raise FirmwareError("The firmware has no data at address 0.")

    for address, data in data_records:
        if address < len(image):
            raise FirmwareError(f"The data at address {address:#x} overlaps.")
        # Check before the gap is filled, the address can be up to 4 GB.
        if address + len(data) > MAX_FIRMWARE_SIZE:
            raise FirmwareError(
                f"The firmware must not be larger than {MAX_FIRMWARE_SIZE} bytes, "
                f"got data at address {address:#x}."
            )
        image.extend(ERASED_FLASH * (address - len(image)))
        image.extend(data)
    return bytes(image)


def _read_hex_data(text: str) -> list[tuple[int, bytes]]:
    """Return the address and the data of each data record in an Intel HEX text."""
    data_records: list[tuple[int, bytes]] = []
    base_address = 0
    end_of_file = False

    for line_number, line in enumerate(text.splitlines(), start=1):
        record = line.strip()
        if not record:
            continue
        if end_of_file:
            raise FirmwareError(f"Line {line_number}: record after the end of file.")

        try:
            address, record_type, data = _parse_hex_record(record)
        except ValueError as err:
            raise FirmwareError(f"Line {line_number}: {err}") from err

        if record_type == HEX_DATA and data:
            data_records.append((base_address + address, data))
        elif record_type == HEX_END_OF_FILE:
            end_of_file = True
        elif record_type in HEX_ADDRESS_SHIFTS:
            base_address = int.from_bytes(data) << HEX_ADDRESS_SHIFTS[record_type]

    if not end_of_file:
        raise FirmwareError("The end of file record is missing.")

    return data_records


def _parse_hex_record(record: str) -> tuple[int, int, bytes]:
    """Return the address, the record type and the data of an Intel HEX record.

    Raise ValueError if the record is not valid.
    """
    if not record.startswith(":"):
        raise ValueError("the start code ':' is missing.")

    # A record has a data length, a two byte address, a type, data and a checksum.
    content = binascii.unhexlify(record[1:])
    if len(content) < 5 or len(content) != content[0] + 5:
        raise ValueError("the record length is wrong.")
    if sum(content) & 0xFF:
        raise ValueError("the checksum is wrong.")

    record_type = content[3]
    data = content[4:-1]
    if record_type not in HEX_DATA_LENGTHS:
        raise ValueError(f"the record type {record_type} is not supported.")
    if HEX_DATA_LENGTHS[record_type] not in (None, len(data)):
        raise ValueError(f"the data length of record type {record_type} is wrong.")

    return int.from_bytes(content[1:3]), record_type, data
