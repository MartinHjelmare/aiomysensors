"""Test the logs of the CLI."""

import logging
from unittest.mock import AsyncMock, patch

import pytest
from typer.testing import CliRunner

from aiomysensors.cli import cli
from aiomysensors.cli.helper import start_gateway
from aiomysensors.gateway import Gateway
from tests.common import MockTransport


@pytest.mark.usefixtures("gateway_handler")
@pytest.mark.parametrize(
    ("args", "level"), [([], logging.INFO), (["--debug"], logging.DEBUG)]
)
def test_debug_option(args: list[str], level: int) -> None:
    """Test that the debug option sets the log level."""
    with patch("aiomysensors.cli.logging.basicConfig") as basic_config:
        result = CliRunner().invoke(cli, [*args, "tcp-gateway", "-H", "1.1.1.1"])

    assert result.exit_code == 0
    basic_config.assert_called_once_with(level=level)


@pytest.mark.parametrize(
    ("line", "level"),
    [
        ("0;255;3;0;9;log message\n", logging.DEBUG),
        ("0;255;3;0;14;Gateway startup complete.\n", logging.INFO),
        # The type of a gust value is the same number as the log message type.
        ("0;1;1;0;9;5.5\n", logging.INFO),
    ],
)
async def test_received_message_level(
    line: str, level: int, caplog: pytest.LogCaptureFixture
) -> None:
    """Test that only the log messages of the gateway are logged as debug."""
    caplog.set_level(logging.DEBUG)
    transport = MockTransport(["0;255;0;0;17;2.0\n", "0;1;0;0;9;\n", line])
    gateway_factory = AsyncMock(return_value=Gateway(transport))

    await start_gateway(gateway_factory)

    received = [
        record for record in caplog.records if record.msg.startswith("Received")
    ]
    assert len(received) == 3
    assert received[-1].levelno == level
