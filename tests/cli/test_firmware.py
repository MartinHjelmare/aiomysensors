"""Test the firmware update from the CLI."""

import logging
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import pytest
import typer
from typer.testing import CliRunner

from aiomysensors import Firmware, Gateway
from aiomysensors.cli import cli
from aiomysensors.cli.helper import start_gateway
from aiomysensors.exceptions import TransportFailedError
from aiomysensors.model.message import Message
from tests.common import MockTransport
from tests.firmware_nodes import OLD_FLASH, REBOOT, BootloaderNode

HEX_TEXT = ":0400000001020304F2\n:00000001FF\n"
FIRMWARE = Firmware.from_bytes(bytes(range(250)), firmware_type=10, version=2)
GATEWAY_COMMANDS = [
    ["mqtt-gateway", "-H", "test.org"],
    ["serial-gateway", "-p", "/test"],
    ["tcp-gateway", "-H", "1.1.1.1"],
]


class NodeTransport(MockTransport):
    """Represent a transport with a node that answers at once."""

    def __init__(self) -> None:
        """Set up the transport and the node."""
        super().__init__([])
        self.node = BootloaderNode(self)

    async def write(self, message: Message) -> None:
        """Let the node process a message that is sent to it."""
        await super().write(message)
        if message.node_id == 1:
            self.node.receive(self.writes[-1])


@pytest.fixture(name="hex_file")
def hex_file_fixture(tmp_path: Path) -> Path:
    """Return the path of an Intel HEX file."""
    path = tmp_path / "sketch.hex"
    path.write_text(HEX_TEXT)
    return path


@pytest.mark.parametrize("command", GATEWAY_COMMANDS)
@pytest.mark.parametrize(
    ("error", "exit_code"), [(None, 0), (TransportFailedError("Lost."), 1)]
)
@pytest.mark.parametrize(
    ("options", "firmware_type", "version"),
    [([], 1, 1), (["--firmware-type", "10", "--firmware-version", "65535"], 10, 65535)],
)
def test_firmware_options(
    command: list[str],
    error: TransportFailedError | None,
    exit_code: int,
    options: list[str],
    firmware_type: int,
    version: int,
    gateway_cli: Mock,
    hex_file: Path,
) -> None:
    """Test the update of a node with each kind of gateway."""
    args = ["--firmware", str(hex_file), "--node", "254", *options, *command]

    with patch("aiomysensors.cli.helper.update_firmware") as update_firmware:
        update_firmware.side_effect = error
        result = CliRunner().invoke(cli, args)

    assert result.exit_code == exit_code
    update_firmware.assert_awaited_once_with(
        gateway_cli,
        254,
        Firmware.from_bytes(
            b"\x01\x02\x03\x04", firmware_type=firmware_type, version=version
        ),
    )


@pytest.mark.parametrize(
    ("options", "error"),
    [
        (["--firmware", "sketch.hex"], "--node"),
        (["--node", "1"], "--firmware"),
        (["--firmware", "sketch.hex", "--node", "0"], "--node"),
        (["--firmware", "sketch.hex", "--node", "255"], "--node"),
        (["--firmware", "missing.hex", "--node", "1"], "missing.hex"),
        (["--firmware", "text.hex", "--node", "1"], "Line 1"),
        (["--firmware", "binary.hex", "--node", "1"], "not an Intel HEX"),
        (
            ["--firmware", "sketch.hex", "--node", "1", "--firmware-type", "65536"],
            "--firmware-type",
        ),
        (
            ["--firmware", "sketch.hex", "--node", "1", "--firmware-version", "-1"],
            "--firmware-version",
        ),
    ],
)
@pytest.mark.usefixtures("hex_file")
def test_firmware_options_invalid(
    options: list[str],
    error: str,
    gateway_handler: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Test that an invalid option or file is a usage error."""
    monkeypatch.chdir(tmp_path)
    Path("text.hex").write_text("not a record\n")
    Path("binary.hex").write_bytes(b"\xff\xfe")

    # Get the error, because the output depends on the terminal.
    result = CliRunner().invoke(
        cli, [*options, "tcp-gateway", "-H", "1.1.1.1"], standalone_mode=False
    )

    assert isinstance(result.exception, typer.BadParameter)
    assert error in result.exception.format_message()
    gateway_handler.assert_not_called()


async def test_firmware_update(caplog: pytest.LogCaptureFixture) -> None:
    """Test that the progress is logged until the node has the firmware."""
    caplog.set_level(logging.INFO)
    transport = NodeTransport()
    # The gateway starts when the port opens.
    transport.messages.extend(
        [
            "0;255;3;0;9;0 MCO:BGN:INIT GW\n",
            "0;255;3;0;14;Gateway startup complete.\n",
            "0;255;3;0;2;2.3.2\n",
        ]
    )

    await start_gateway(AsyncMock(return_value=Gateway(transport)), (1, FIRMWARE))

    assert transport.writes.count(REBOOT) == 1
    assert transport.node.flash == FIRMWARE.data
    messages = [
        record.getMessage()
        for record in caplog.records
        if record.name == "aiomysensors"
    ]
    assert "Gateway startup complete." in messages.pop(1)
    assert "2.3.2" in messages.pop(2)
    assert messages == [
        "Firmware update of node 1: assigned, 0 %",
        "Asked node 1 to restart. Restart it by hand if the update does not start",
        *(
            f"Firmware update of node 1: transferring, {progress} %"
            for progress in (0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100)
        ),
        "Firmware update of node 1: installed, 100 %",
    ]


async def test_firmware_update_waits_for_gateway() -> None:
    """Test that the node is not asked to restart before the gateway is ready."""
    transport = NodeTransport()
    transport.messages.append("0;255;3;0;9;0 MCO:BGN:INIT GW\n")

    with pytest.raises(typer.Exit):
        await start_gateway(AsyncMock(return_value=Gateway(transport)), (1, FIRMWARE))

    assert REBOOT not in transport.writes


async def test_firmware_update_started_by_node(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test that a node that starts by itself is not asked to restart."""
    caplog.set_level(logging.INFO)
    transport = NodeTransport()
    transport.node.start()
    transport.messages.append("0;255;3;0;2;2.3.2\n")

    await start_gateway(AsyncMock(return_value=Gateway(transport)), (1, FIRMWARE))

    assert REBOOT not in transport.writes
    assert "Asked node" not in caplog.text
    assert transport.node.flash == FIRMWARE.data


async def test_firmware_update_already_installed() -> None:
    """Test a node that has the firmware and starts by itself."""
    transport = NodeTransport()
    firmware = Firmware.from_bytes(OLD_FLASH, firmware_type=10, version=1)
    transport.node.start()

    await start_gateway(AsyncMock(return_value=Gateway(transport)), (1, firmware))

    assert REBOOT not in transport.writes
    assert transport.node.flash == OLD_FLASH


async def test_firmware_update_transport_failed() -> None:
    """Test that the CLI fails when the connection is lost during a transfer."""
    transport = NodeTransport()
    transport.node.start()

    with (
        patch.object(transport.node, "receive_block"),
        pytest.raises(typer.Exit) as error,
    ):
        await start_gateway(AsyncMock(return_value=Gateway(transport)), (1, FIRMWARE))

    assert error.value.exit_code == 1
