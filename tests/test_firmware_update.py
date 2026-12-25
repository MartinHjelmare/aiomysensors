"""Test the firmware update of a node."""

import logging
from unittest.mock import patch

import pytest

from aiomysensors import Firmware
from aiomysensors.exceptions import (
    FirmwareError,
    InvalidMessageError,
    MissingNodeError,
)
from aiomysensors.gateway import Gateway
from aiomysensors.model.firmware import FirmwareConfigRequest, FirmwareUpdateState
from aiomysensors.model.node import Node
from aiomysensors.model.protocol import PROTOCOL_VERSIONS
from tests.common import LogsMessageError, MockTransport
from tests.firmware_nodes import (
    OLD_FLASH,
    REBOOT,
    BootloaderNode,
    SketchNode,
    run_node,
)

# 16 blocks, with other data in each block.
FIRMWARE = Firmware.from_bytes(bytes(range(250)), firmware_type=10, version=2)
CONFIG_REQUEST = "1;255;4;0;0;0A000100080034120103\n"
CONFIG_RESPONSE = f"1;255;4;0;1;0A0002001000{FIRMWARE.crc.to_bytes(2, 'little').hex()}"


@pytest.fixture(name="bootloader_node")
def bootloader_node_fixture(transport: MockTransport) -> BootloaderNode:
    """Return a node with MYSBootloader."""
    return BootloaderNode(transport)


@pytest.fixture(name="sketch_node")
def sketch_node_fixture(transport: MockTransport) -> SketchNode:
    """Return a node that updates from the sketch."""
    return SketchNode(transport)


@pytest.mark.parametrize("node_class", [BootloaderNode, SketchNode])
@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
async def test_firmware_update(
    node_class: type[BootloaderNode | SketchNode],
    gateway: Gateway,
    transport: MockTransport,
) -> None:
    """Test the update of a node that is not known."""
    node = node_class(transport)
    gateway.assign_firmware(1, FIRMWARE)
    update = gateway.firmware_updates[1]
    assert update.firmware is FIRMWARE
    assert update.state is FirmwareUpdateState.ASSIGNED
    assert update.progress == 0

    node.start()
    await run_node(gateway, node)

    assert node.flash == FIRMWARE.data
    assert gateway.firmware_updates[1] is update
    update_state: FirmwareUpdateState = update.state
    assert update_state is FirmwareUpdateState.INSTALLED
    assert update.progress == 1
    assert not update.is_active

    # The node keeps the firmware when it starts again.
    node.start()
    await run_node(gateway, node)

    assert node.flash == FIRMWARE.data
    assert update.state is FirmwareUpdateState.INSTALLED


async def test_firmware_update_progress(
    gateway: Gateway, bootloader_node: BootloaderNode
) -> None:
    """Test the state and the progress of a transfer."""
    gateway.assign_firmware(1, FIRMWARE)
    update = gateway.firmware_updates[1]

    bootloader_node.start()
    # The config request and the first four of the 16 blocks.
    await run_node(gateway, bootloader_node, 5)

    assert update.state is FirmwareUpdateState.TRANSFERRING
    assert update.block == 12
    assert update.progress == 0.25
    assert update.is_active


async def test_firmware_update_lost_answer(
    gateway: Gateway, bootloader_node: BootloaderNode
) -> None:
    """Test that a node gets a block again when it asks again."""
    gateway.assign_firmware(1, FIRMWARE)
    bootloader_node.start()
    await run_node(gateway, bootloader_node, 5)

    bootloader_node.send_block_request()
    await run_node(gateway, bootloader_node)

    assert bootloader_node.flash == FIRMWARE.data
    assert gateway.firmware_updates[1].state is FirmwareUpdateState.INSTALLED


async def test_firmware_update_bootloader_starts_again(
    gateway: Gateway, bootloader_node: BootloaderNode
) -> None:
    """Test that a bootloader that gave up can start the update again."""
    gateway.assign_firmware(1, FIRMWARE)
    update = gateway.firmware_updates[1]
    bootloader_node.start()
    await run_node(gateway, bootloader_node, 5)

    bootloader_node.give_up()
    await run_node(gateway, bootloader_node, 1)

    assert update.state is FirmwareUpdateState.ASSIGNED
    assert update.progress == 0
    assert update.is_active

    bootloader_node.give_up()
    await run_node(gateway, bootloader_node)

    assert bootloader_node.flash == FIRMWARE.data
    update_state: FirmwareUpdateState = update.state
    assert update_state is FirmwareUpdateState.INSTALLED


async def test_firmware_update_sketch_stopped(
    gateway: Gateway, sketch_node: SketchNode, caplog: pytest.LogCaptureFixture
) -> None:
    """Test a sketch that reports the new firmware after a transfer that stopped."""
    gateway.assign_firmware(1, FIRMWARE)
    update = gateway.firmware_updates[1]
    sketch_node.start()
    # The config request, the presentation and four blocks.
    await run_node(gateway, sketch_node, 6)
    assert update.state is FirmwareUpdateState.TRANSFERRING

    # The node can present itself more than one time.
    for _ in range(2):
        caplog.clear()
        sketch_node.present()
        await run_node(gateway, sketch_node)

        assert sketch_node.flash == OLD_FLASH
        update_state: FirmwareUpdateState = update.state
        assert update_state is FirmwareUpdateState.ASSIGNED
        assert update.progress == 0
        assert not update.is_active
        assert "transfer to node 1 stopped before the end" in caplog.text

    sketch_node.start()
    await run_node(gateway, sketch_node)

    assert sketch_node.flash == FIRMWARE.data
    assert update.state is FirmwareUpdateState.INSTALLED


async def test_firmware_update_sketch_no_flash(
    gateway: Gateway, sketch_node: SketchNode
) -> None:
    """Test a sketch that accepts the firmware but never asks for a block."""
    gateway.assign_firmware(1, FIRMWARE)
    sketch_node.has_external_flash = False
    sketch_node.start()
    await run_node(gateway, sketch_node)

    sketch_node.present()
    await run_node(gateway, sketch_node)

    assert sketch_node.flash == OLD_FLASH
    assert gateway.firmware_updates[1].state is FirmwareUpdateState.ASSIGNED
    assert gateway.firmware_updates[1].progress == 0


@pytest.mark.parametrize(("firmware_type", "version"), [(10, 2), (11, 1)])
async def test_firmware_update_bootloader_same_data(
    firmware_type: int,
    version: int,
    gateway: Gateway,
    bootloader_node: BootloaderNode,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test a bootloader that has the firmware after a transfer that stopped.

    The blocks that are missing are the same in the old firmware.
    """
    firmware = Firmware.from_bytes(
        OLD_FLASH, firmware_type=firmware_type, version=version
    )
    gateway.assign_firmware(1, firmware)
    bootloader_node.start()
    await run_node(gateway, bootloader_node, 1)

    # The data is the same, but the node still asks for the firmware.
    assert gateway.firmware_updates[1].state is FirmwareUpdateState.ASSIGNED

    bootloader_node.start()
    await run_node(gateway, bootloader_node, 5)

    bootloader_node.start()
    await run_node(gateway, bootloader_node)

    assert gateway.firmware_updates[1].state is FirmwareUpdateState.INSTALLED
    assert not caplog.records


async def test_firmware_update_assign_same_firmware(
    gateway: Gateway, sketch_node: SketchNode
) -> None:
    """Test that a transfer that stopped is known when the firmware is the same."""
    gateway.assign_firmware(1, FIRMWARE)
    sketch_node.start()
    await run_node(gateway, sketch_node, 6)

    gateway.assign_firmware(
        1, Firmware.from_bytes(bytes(range(250)), firmware_type=10, version=2)
    )
    sketch_node.present()
    await run_node(gateway, sketch_node)

    assert sketch_node.flash == OLD_FLASH
    assert gateway.firmware_updates[1].state is FirmwareUpdateState.ASSIGNED


@pytest.mark.parametrize("node_class", [BootloaderNode, SketchNode])
async def test_firmware_update_assign_during_transfer(
    node_class: type[BootloaderNode | SketchNode],
    gateway: Gateway,
    transport: MockTransport,
) -> None:
    """Test to assign another firmware during a transfer."""
    node = node_class(transport)
    new_firmware = Firmware.from_bytes(b"new", firmware_type=10, version=3)
    gateway.assign_firmware(1, FIRMWARE)
    node.start()
    await run_node(gateway, node, 5)

    gateway.assign_firmware(1, new_firmware)
    node.send_block_request()
    await run_node(gateway, node)

    # The node asks for the old firmware and gets no answer.
    assert gateway.firmware_updates[1].state is FirmwareUpdateState.ASSIGNED

    node.start()
    await run_node(gateway, node)

    assert node.flash == new_firmware.data
    assert gateway.firmware_updates[1].state is FirmwareUpdateState.INSTALLED


@pytest.mark.parametrize("message_schema", ["2.3"], indirect=True)
async def test_firmware_update_sleeping_node(
    gateway: Gateway, bootloader_node: BootloaderNode
) -> None:
    """Test that a node that was sleeping gets the answers at once."""
    node = gateway.nodes[1] = Node(node_id=1, node_type=17, protocol_version="2.3")
    node.sleeping = True
    gateway.assign_firmware(1, FIRMWARE)

    bootloader_node.start()
    await run_node(gateway, bootloader_node)

    assert bootloader_node.flash == FIRMWARE.data


@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
@pytest.mark.parametrize(
    "line",
    [
        CONFIG_REQUEST,
        "1;255;4;0;2;0A0002000F00\n",
    ],
    ids=["config", "block"],
)
async def test_firmware_request_no_assignment(
    line: str, gateway: Gateway, transport: MockTransport
) -> None:
    """Test that a node without a firmware gets no answer, also when unknown."""
    transport.messages.append(line)

    await anext(gateway.listen())

    assert transport.writes == []

    gateway.assign_firmware(1, FIRMWARE)
    gateway.unassign_firmware(1)
    # It is fine to remove an assignment that does not exist.
    gateway.unassign_firmware(1)
    transport.messages.append(line)

    await anext(gateway.listen())

    assert transport.writes == []
    assert not gateway.firmware_updates


@pytest.mark.parametrize(
    ("payload", "request_"),
    [
        ("0A000100080034120103", FirmwareConfigRequest(10, 1, 8, 0x1234, 0x0301)),
        (
            "0A0001000800341203011002050006000000",
            FirmwareConfigRequest(10, 1, 8, 0x1234, 0x0103, 16, 2, 5, 6),
        ),
    ],
)
async def test_node_firmware(
    payload: str,
    request_: FirmwareConfigRequest,
    gateway: Gateway,
    transport: MockTransport,
) -> None:
    """Test the firmware that a known node reports, and the answer to it."""
    node = gateway.nodes[1] = Node(node_id=1, node_type=17, protocol_version="2.0")
    gateway.assign_firmware(1, FIRMWARE)
    transport.messages.append(f"1;255;4;0;0;{payload}\n")

    await anext(gateway.listen())

    assert node.firmware == request_
    assert [write.lower() for write in transport.writes] == [
        f"{CONFIG_RESPONSE.lower()}\n"
    ]


@pytest.mark.parametrize(
    "payload",
    [
        "0B0002000F00",  # Another type
        "0A0003000F00",  # Another version
        "0A0002001000",  # A block after the last block
    ],
)
async def test_firmware_block_not_assigned(
    payload: str, gateway: Gateway, transport: MockTransport
) -> None:
    """Test a request for a block that is not in the assigned firmware."""
    gateway.assign_firmware(1, FIRMWARE)
    transport.messages.append(f"1;255;4;0;2;{payload}\n")

    await anext(gateway.listen())

    assert transport.writes == []
    assert gateway.firmware_updates[1].state is FirmwareUpdateState.ASSIGNED


async def test_firmware_block_size_not_supported(
    gateway: Gateway, transport: MockTransport, caplog: pytest.LogCaptureFixture
) -> None:
    """Test that a node with a block size of 8 bytes gets no firmware."""
    gateway.assign_firmware(1, FIRMWARE)
    transport.messages.append("1;255;4;0;0;0A0001000800341203010802050006000000\n")

    with caplog.at_level(logging.WARNING):
        await anext(gateway.listen())

    assert transport.writes == []
    assert "the block size 8 is not supported" in caplog.text


@pytest.mark.parametrize("message_type", [0, 2])
async def test_firmware_request_invalid_payload(
    message_type: int, gateway: Gateway, transport: MockTransport
) -> None:
    """Test a firmware request with a payload that is not valid."""
    gateway.assign_firmware(1, FIRMWARE)
    transport.messages.append(f"1;255;4;0;{message_type};0A00\n")

    with LogsMessageError(InvalidMessageError, match="The firmware payload must be"):
        await anext(gateway.listen())

    assert transport.writes == []


@pytest.mark.parametrize("message_schema", ["2.0"], indirect=True)
@pytest.mark.parametrize(
    "line",
    [CONFIG_REQUEST, "1;255;4;0;2;0A0002000F00\n"],
    ids=["offer", "block"],
)
async def test_no_presentation_request_during_transfer(
    line: str, gateway: Gateway, transport: MockTransport
) -> None:
    """Test that the library does not stop a transfer with a presentation request."""
    set_command = "1;0;1;0;0;25.0\n"
    gateway.assign_firmware(1, FIRMWARE)

    with patch("aiomysensors.model.firmware.time") as mock_time:
        mock_time.monotonic.return_value = 100.0
        transport.messages.append(line)
        await anext(gateway.listen())
        transport.writes.clear()

        for now, writes in ((109.9, []), (110.0, ["1;255;3;0;19;\n"])):
            mock_time.monotonic.return_value = now
            transport.messages.append(set_command)
            with LogsMessageError(MissingNodeError):
                await anext(gateway.listen())

            assert transport.writes == writes


async def test_assign_firmware_again(
    gateway: Gateway, bootloader_node: BootloaderNode
) -> None:
    """Test that a new firmware replaces the assigned firmware."""
    new_firmware = Firmware.from_bytes(b"new", firmware_type=10, version=1)
    gateway.assign_firmware(1, FIRMWARE)
    bootloader_node.start()
    await run_node(gateway, bootloader_node)

    gateway.assign_firmware(1, new_firmware)

    assert gateway.firmware_updates[1].state is FirmwareUpdateState.ASSIGNED

    bootloader_node.start()
    await run_node(gateway, bootloader_node)

    assert bootloader_node.flash == new_firmware.data


@pytest.mark.parametrize("node_id", [-1, 0, 255])
def test_assign_firmware_invalid_node_id(node_id: int, gateway: Gateway) -> None:
    """Test to assign a firmware to a node id that is not valid."""
    with pytest.raises(ValueError, match="between 1 and 254"):
        gateway.assign_firmware(node_id, FIRMWARE)

    assert not gateway.firmware_updates


def test_remove_node_with_firmware(gateway: Gateway) -> None:
    """Test that the firmware is not assigned to a new node with the same id."""
    gateway.nodes[1] = Node(node_id=1, node_type=17, protocol_version="2.0")
    gateway.assign_firmware(1, FIRMWARE)

    gateway.remove_node(1)

    assert not gateway.firmware_updates


@pytest.mark.parametrize("node_class", [BootloaderNode, SketchNode])
@pytest.mark.parametrize("message_schema", list(PROTOCOL_VERSIONS), indirect=True)
async def test_request_firmware_update(
    node_class: type[BootloaderNode | SketchNode],
    gateway: Gateway,
    transport: MockTransport,
) -> None:
    """Test to start the update of a node that is not known."""
    node = node_class(transport)
    gateway.assign_firmware(1, FIRMWARE)

    await gateway.request_firmware_update(1)

    assert transport.writes == [REBOOT]
    assert gateway.firmware_updates[1].state is FirmwareUpdateState.ASSIGNED

    node.receive(transport.writes.pop())
    await run_node(gateway, node)

    assert node.flash == FIRMWARE.data
    assert gateway.firmware_updates[1].state is FirmwareUpdateState.INSTALLED

    # The node can start again to check the firmware.
    transport.writes.clear()
    await gateway.request_firmware_update(1)

    assert transport.writes == [REBOOT]


async def test_request_firmware_update_after_stopped_transfer(
    gateway: Gateway, sketch_node: SketchNode, transport: MockTransport
) -> None:
    """Test to start an update again when a node ignores the offer until it starts."""
    gateway.assign_firmware(1, FIRMWARE)
    sketch_node.start()
    await run_node(gateway, sketch_node, 6)
    sketch_node.present()
    await run_node(gateway, sketch_node)
    transport.writes.clear()

    assert sketch_node.flash == OLD_FLASH

    await gateway.request_firmware_update(1)

    assert transport.writes == [REBOOT]

    sketch_node.receive(transport.writes.pop())
    await run_node(gateway, sketch_node)

    assert sketch_node.flash == FIRMWARE.data


async def test_request_firmware_update_active(
    gateway: Gateway, transport: MockTransport
) -> None:
    """Test that a node does not start again during a transfer."""
    gateway.assign_firmware(1, FIRMWARE)

    with patch("aiomysensors.model.firmware.time") as mock_time:
        mock_time.monotonic.return_value = 100.0
        transport.messages.append(CONFIG_REQUEST)
        await anext(gateway.listen())
        transport.writes.clear()

        for now, writes in ((109.9, []), (110.0, [REBOOT])):
            mock_time.monotonic.return_value = now
            await gateway.request_firmware_update(1)

            assert transport.writes == writes


async def test_request_firmware_update_not_assigned(
    gateway: Gateway, transport: MockTransport
) -> None:
    """Test to start an update of a node without an assigned firmware."""
    with pytest.raises(FirmwareError, match="node 1"):
        await gateway.request_firmware_update(1)

    assert not transport.writes


@pytest.mark.parametrize("message_schema", ["2.2"], indirect=True)
async def test_request_firmware_update_sleeping_node(
    gateway: Gateway, transport: MockTransport
) -> None:
    """Test that the update of a sleeping node starts when the node wakes up."""
    node = Node(node_id=1, node_type=17, protocol_version="2.2")
    node.sleeping = True
    gateway.nodes[1] = node
    gateway.assign_firmware(1, FIRMWARE)

    await gateway.request_firmware_update(1)
    await gateway.request_firmware_update(1)

    assert not transport.writes

    transport.messages.append("1;255;3;0;32;500\n")
    await anext(gateway.listen())

    assert transport.writes == [REBOOT]


@pytest.mark.parametrize("message_schema", ["2.2"], indirect=True)
async def test_request_firmware_update_late_wake_up(
    gateway: Gateway, sketch_node: SketchNode, transport: MockTransport
) -> None:
    """Test that a waiting restart does not stop a transfer that has started."""
    wake_up = "1;255;3;0;32;500\n"
    node = Node(node_id=1, node_type=17, protocol_version="2.2")
    node.sleeping = True
    gateway.nodes[1] = node
    gateway.assign_firmware(1, FIRMWARE)
    await gateway.request_firmware_update(1)

    # The user restarts the node, and its sleep time ends before the transfer.
    sketch_node.start()
    await run_node(gateway, sketch_node, 6)
    transport.writes.clear()
    transport.messages.append(wake_up)
    await anext(gateway.listen())

    assert gateway.firmware_updates[1].is_active
    assert not transport.writes


@pytest.mark.parametrize("assign_again", [False, True])
@pytest.mark.parametrize("message_schema", ["2.2"], indirect=True)
async def test_request_firmware_update_present_before_restart(
    assign_again: bool,
    gateway: Gateway,
    sketch_node: SketchNode,
    transport: MockTransport,
) -> None:
    """Test that a waiting restart is kept when the node did not restart.

    The state is not right if the firmware was assigned again after the transfer
    stopped.
    """
    gateway.assign_firmware(1, FIRMWARE)
    sketch_node.start()
    await run_node(gateway, sketch_node, 6)
    if assign_again:
        gateway.unassign_firmware(1)
        gateway.assign_firmware(1, FIRMWARE)
    gateway.nodes[1].sleeping = True
    with patch("aiomysensors.model.firmware.time") as mock_time:
        mock_time.monotonic.return_value = float("inf")
        await gateway.request_firmware_update(1)

    sketch_node.present()
    transport.messages.append("1;255;3;0;32;500\n")
    await run_node(gateway, sketch_node)

    assert sketch_node.flash == FIRMWARE.data


@pytest.mark.parametrize("node_class", [BootloaderNode, SketchNode])
async def test_request_firmware_update_other_firmware(
    node_class: type[BootloaderNode | SketchNode],
    gateway: Gateway,
    transport: MockTransport,
) -> None:
    """Test to start the update to another firmware during a transfer."""
    node = node_class(transport)
    new_firmware = Firmware.from_bytes(b"new", firmware_type=10, version=3)
    gateway.assign_firmware(1, FIRMWARE)
    node.start()
    await run_node(gateway, node, 6)
    transport.writes.clear()

    gateway.assign_firmware(1, new_firmware)
    await gateway.request_firmware_update(1)

    assert transport.writes == [REBOOT]

    node.receive(transport.writes.pop())
    if isinstance(node, BootloaderNode):
        # The bootloader ignores the restart, and gets no answer for the old firmware.
        assert not transport.messages
        node.give_up()
    await run_node(gateway, node)

    assert node.flash == new_firmware.data
