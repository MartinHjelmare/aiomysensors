"""Test the CLI for the serial gateway."""

from unittest.mock import AsyncMock

import pytest
from typer.testing import CliRunner

from aiomysensors.cli import cli
from aiomysensors.exceptions import AIOMySensorsError


@pytest.mark.parametrize(
    "error",
    [
        None,
        AIOMySensorsError(),
        KeyboardInterrupt(),
    ],
)
@pytest.mark.parametrize(
    "args",
    [["serial-gateway", "-p", "/test"]],
)
def test_serial_gateway(
    gateway_handler: AsyncMock, args: list[str], error: BaseException | None
) -> None:
    """Test the serial gateway CLI."""
    gateway_handler.side_effect = error
    runner = CliRunner()
    result = runner.invoke(cli, args)
    assert result.exit_code == 0
