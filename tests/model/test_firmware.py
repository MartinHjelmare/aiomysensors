"""Test the firmware image and the payloads of the firmware messages."""

import pytest

from aiomysensors.exceptions import FirmwareError, InvalidMessageError
from aiomysensors.model.firmware import (
    Firmware,
    FirmwareBlockRequest,
    FirmwareBlockResponse,
    FirmwareConfigRequest,
    FirmwareConfigResponse,
)

BLOCK_DATA = bytes(range(16))
END_RECORD = ":00000001FF"


def hex_record(address: int, record_type: int, data: bytes) -> str:
    """Return an Intel HEX record with a correct checksum."""
    content = bytes([len(data), *address.to_bytes(2), record_type, *data])
    return f":{content.hex().upper()}{-sum(content) & 0xFF:02X}"


def test_firmware_from_bytes_padding() -> None:
    """Test that an image is padded to a full flash page."""
    firmware = Firmware.from_bytes(b"123456789", firmware_type=10, version=3)

    assert firmware.firmware_type == 10
    assert firmware.version == 3
    assert firmware.data == b"123456789" + b"\xff" * 119
    assert firmware.blocks == 8


def test_firmware_from_bytes_full_page() -> None:
    """Test that a full flash page is not padded."""
    data = BLOCK_DATA * 8

    firmware = Firmware.from_bytes(data, firmware_type=10, version=3)

    assert firmware.data == data
    assert firmware.blocks == 8


@pytest.mark.parametrize(
    ("data", "crc"),
    [
        (b"123456789", 0x8F5C),
        (BLOCK_DATA * 8, 0x918C),
    ],
)
def test_firmware_crc(data: bytes, crc: int) -> None:
    """Test the crc of the padded image.

    The values are the CRC-16/MODBUS, calculated with another implementation that
    gives the published check value 0x4B37 for b"123456789" without padding.
    """
    firmware = Firmware.from_bytes(data, firmware_type=10, version=3)

    assert firmware.crc == crc


def test_firmware_get_block() -> None:
    """Test getting the data of a block."""
    data = b"".join(bytes([index]) * 16 for index in range(7)) + b"\x07"
    firmware = Firmware.from_bytes(data, firmware_type=10, version=3)

    assert firmware.get_block(0) == b"\x00" * 16
    assert firmware.get_block(6) == b"\x06" * 16
    assert firmware.get_block(7) == b"\x07" + b"\xff" * 15


@pytest.mark.parametrize("index", [-1, 8])
def test_firmware_get_block_out_of_range(index: int) -> None:
    """Test getting a block that is not in the firmware."""
    firmware = Firmware.from_bytes(BLOCK_DATA, firmware_type=10, version=3)

    with pytest.raises(IndexError):
        firmware.get_block(index)


def test_firmware_max_size() -> None:
    """Test the largest firmware."""
    firmware = Firmware.from_bytes(bytes(65528 * 16), firmware_type=10, version=3)

    assert firmware.blocks == 65528


def test_firmware_from_hex_max_size() -> None:
    """Test an Intel HEX text with data at the highest address."""
    text = "\n".join(
        [
            hex_record(0, 0, b"1"),
            hex_record(0, 4, b"\x00\x0f"),
            hex_record(0xFF7F, 0, b"2"),
            END_RECORD,
        ],
    )

    firmware = Firmware.from_hex(text, firmware_type=10, version=3)

    assert firmware.blocks == 65528
    assert firmware.data[-1:] == b"2"


def test_firmware_repr() -> None:
    """Test that the image is not in the representation of the firmware."""
    firmware = Firmware.from_bytes(BLOCK_DATA * 8, firmware_type=10, version=3)

    assert repr(firmware) == "Firmware(firmware_type=10, version=3, crc=37260)"


@pytest.mark.parametrize("number", [0, 65535])
def test_firmware_number_limits(number: int) -> None:
    """Test the lowest and the highest firmware type and version."""
    firmware = Firmware.from_bytes(BLOCK_DATA, firmware_type=number, version=number)

    assert firmware.firmware_type == number
    assert firmware.version == number


@pytest.mark.parametrize(
    ("data", "firmware_type", "version", "error"),
    [
        (b"", 10, 3, "no data"),
        (BLOCK_DATA, -1, 3, "firmware type must be between"),
        (BLOCK_DATA, 65536, 3, "firmware type must be between"),
        (BLOCK_DATA, 10, -1, "firmware version must be between"),
        (BLOCK_DATA, 10, 65536, "firmware version must be between"),
        (bytes(65528 * 16 + 1), 10, 3, "must not be larger"),
    ],
)
def test_firmware_from_bytes_invalid(
    data: bytes, firmware_type: int, version: int, error: str
) -> None:
    """Test a firmware that is not valid."""
    with pytest.raises(FirmwareError, match=error):
        Firmware.from_bytes(data, firmware_type=firmware_type, version=version)


def test_firmware_from_hex() -> None:
    """Test an Intel HEX text, with a gap between the data records."""
    text = (
        ":020000040000FA\n"
        ":100000000C9434000C943E000C943E000C943E0082\n"
        "\n"
        ":0400200001020304D2\n"
        ":0400000300003000C9\n"
        ":0400000500000000F7\n"
        ":00000001FF\n"
    )

    firmware = Firmware.from_hex(text, firmware_type=10, version=3)

    assert firmware.firmware_type == 10
    assert firmware.version == 3
    assert firmware.data == (
        bytes.fromhex("0C9434000C943E000C943E000C943E00")
        + b"\xff" * 16
        + b"\x01\x02\x03\x04"
        + b"\xff" * 92
    )


@pytest.mark.parametrize(
    "address_record",
    [
        hex_record(0, 2, b"\x10\x00"),  # Segment address, times 16
        hex_record(0, 4, b"\x00\x01"),  # Linear address, times 65536
    ],
)
def test_firmware_from_hex_extended_address(address_record: str) -> None:
    """Test an Intel HEX text with data above 64 KB."""
    text = "\r\n".join(
        [
            hex_record(0, 0, b"\x02"),
            address_record,
            hex_record(0x20, 0, b"\x01"),
            END_RECORD,
        ],
    )

    firmware = Firmware.from_hex(text, firmware_type=10, version=3)

    assert firmware.data == b"\x02" + b"\xff" * 65567 + b"\x01" + b"\xff" * 95


def test_firmware_from_hex_records_not_in_order() -> None:
    """Test an Intel HEX text with the highest address first."""
    text = "\n".join(
        [hex_record(1, 0, b"\x02"), hex_record(0, 0, b"\x01"), END_RECORD],
    )

    firmware = Firmware.from_hex(text, firmware_type=10, version=3)

    assert firmware.data == b"\x01\x02" + b"\xff" * 126


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("", "end of file record is missing"),
        (hex_record(0, 0, b"\x01"), "end of file record is missing"),
        (END_RECORD, "no data"),
        (f"\n0100000001FE\n{END_RECORD}", "Line 2: the start code"),
        (":01000000GGFE", "Line 1: "),
        (":01000000 01FE", "Line 1: "),
        (":010000000", "Line 1: "),
        (":", "Line 1: the record length"),
        (":0200000001FD", "Line 1: the record length"),
        (":0100000001FD", "Line 1: the checksum"),
        (hex_record(0, 6, b""), "Line 1: the record type 6"),
        (hex_record(0, 4, b"\x01"), "Line 1: the data length of record type 4"),
        (f"{END_RECORD}\n{hex_record(0, 0, b'1')}", "Line 2: record after the end"),
        (
            "\n".join(
                [
                    hex_record(0, 0, b"1"),
                    hex_record(0, 4, b"\x00\x0f"),
                    hex_record(0xFF7F, 0, b"12"),
                    END_RECORD,
                ],
            ),
            "must not be larger",
        ),
        (f"{hex_record(1, 0, b'1')}\n{END_RECORD}", "no data at address 0"),
        (
            "\n".join([hex_record(0, 0, b"12"), hex_record(1, 0, b"3"), END_RECORD]),
            "address 0x1 overlaps",
        ),
        (f"{hex_record(0x7000, 0, b'')}\n{END_RECORD}", "no data"),
    ],
)
def test_firmware_from_hex_invalid(text: str, error: str) -> None:
    """Test an Intel HEX text that is not valid."""
    with pytest.raises(FirmwareError, match=error):
        Firmware.from_hex(text, firmware_type=10, version=3)


@pytest.mark.parametrize(
    ("payload", "request_", "bootloader_major", "bootloader_minor"),
    [
        (
            "0A00030080073412" + "0103",
            FirmwareConfigRequest(10, 3, 1920, 0x1234, 0x0301),
            1,
            3,
        ),  # MYSBootloader 1.3
        (
            "0A00030080073412" + "0301" + "10" + "02" + "0605" + "0D0C0B0A",
            FirmwareConfigRequest(
                firmware_type=10,
                version=3,
                blocks=1920,
                crc=0x1234,
                bootloader_version=0x0103,
                block_size=16,
                image_committed=2,
                image_revision=0x0506,
                image_build_number=0x0A0B0C0D,
            ),
            3,
            1,
        ),  # Firmware protocol 3.1
    ],
)
def test_firmware_config_request(
    payload: str,
    request_: FirmwareConfigRequest,
    bootloader_major: int,
    bootloader_minor: int,
) -> None:
    """Test the payload of a firmware config request."""
    assert FirmwareConfigRequest.from_payload(payload) == request_
    assert FirmwareConfigRequest.from_payload(payload.lower()) == request_
    assert request_.to_payload() == payload
    assert request_.bootloader_major == bootloader_major
    assert request_.bootloader_minor == bootloader_minor


def test_firmware_config_response() -> None:
    """Test the payload of a firmware config response."""
    payload = "0A00030080073412"
    response = FirmwareConfigResponse(10, 3, 1920, 0x1234)

    assert FirmwareConfigResponse.from_payload(payload) == response
    assert response.to_payload() == payload


def test_firmware_config_response_from_firmware() -> None:
    """Test a firmware config response for a firmware."""
    firmware = Firmware.from_bytes(BLOCK_DATA * 8, firmware_type=10, version=3)

    response = FirmwareConfigResponse.from_firmware(firmware)

    assert response == FirmwareConfigResponse(10, 3, 8, 0x918C)


def test_firmware_block_request() -> None:
    """Test the payload of a firmware block request."""
    payload = "0A0003007F07"
    request = FirmwareBlockRequest(10, 3, 1919)

    assert FirmwareBlockRequest.from_payload(payload) == request
    assert request.to_payload() == payload


def test_firmware_block_response() -> None:
    """Test the payload of a firmware block response."""
    payload = "0A0003007F07" + "000102030405060708090A0B0C0D0E0F"
    response = FirmwareBlockResponse(10, 3, 1919, BLOCK_DATA)

    assert FirmwareBlockResponse.from_payload(payload) == response
    assert response.to_payload() == payload


@pytest.mark.parametrize("data", [BLOCK_DATA[:-1], BLOCK_DATA + b"\x00"])
def test_firmware_block_response_invalid_data(data: bytes) -> None:
    """Test a firmware block response with block data of the wrong length."""
    with pytest.raises(ValueError, match="must be 16 bytes"):
        FirmwareBlockResponse(10, 3, 0, data).to_payload()


@pytest.mark.parametrize(
    ("payload_class", "sizes"),
    [
        (FirmwareConfigRequest, "10 or 18"),
        (FirmwareConfigResponse, "8"),
        (FirmwareBlockRequest, "6"),
        (FirmwareBlockResponse, "22"),
    ],
)
def test_firmware_payload_invalid(
    payload_class: type[
        FirmwareConfigRequest
        | FirmwareConfigResponse
        | FirmwareBlockRequest
        | FirmwareBlockResponse
    ],
    sizes: str,
) -> None:
    """Test a payload that is not hex or that has the wrong length."""
    for payload in ("0A0", "0G", "0A 00", "é0"):
        with pytest.raises(InvalidMessageError, match="must be a hex string"):
            payload_class.from_payload(payload)

    for payload in ("", "0A000300800734120103FF"):
        with pytest.raises(InvalidMessageError, match=f"must be {sizes} bytes"):
            payload_class.from_payload(payload)
