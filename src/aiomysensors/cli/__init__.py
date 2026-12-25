"""Provide a CLI for aiomysensors."""

import logging
from pathlib import Path
from typing import Annotated

import typer

from aiomysensors.exceptions import FirmwareError
from aiomysensors.gateway import Gateway
from aiomysensors.model.const import MAX_NODE_ID
from aiomysensors.model.firmware import MAX_UINT16, Firmware
from aiomysensors.transport.mqtt_client import MQTTClient
from aiomysensors.transport.serial import SerialTransport
from aiomysensors.transport.tcp import TCPTransport

from .helper import run_gateway

cli = typer.Typer()


@cli.callback()
def main(
    ctx: typer.Context,
    *,
    debug: Annotated[
        bool,
        typer.Option("--debug", help="Show debug logs."),
    ] = False,
    firmware: Annotated[
        Path | None,
        typer.Option(
            "--firmware",
            exists=True,
            dir_okay=False,
            readable=True,
            help="Intel HEX file to update the node with. Needs --node.",
        ),
    ] = None,
    node: Annotated[
        int | None,
        typer.Option(
            "--node",
            min=1,
            max=MAX_NODE_ID,
            help="Id of the node to update. Needs --firmware.",
        ),
    ] = None,
    firmware_type: Annotated[
        int,
        typer.Option(
            "--firmware-type",
            min=0,
            max=MAX_UINT16,
            help="Type number that the node stores. Used with --firmware.",
        ),
    ] = 1,
    firmware_version: Annotated[
        int,
        typer.Option(
            "--firmware-version",
            min=0,
            max=MAX_UINT16,
            help="Version number that the node stores. Used with --firmware.",
        ),
    ] = 1,
) -> None:
    """Connect to a MySensors gateway and log the received messages.

    With --firmware and --node, update the firmware of a node and exit.
    """
    logging.basicConfig(level=logging.DEBUG if debug else logging.INFO)

    if firmware is None and node is None:
        return
    if firmware is None or node is None:
        raise typer.BadParameter("--firmware and --node must be used together.")

    try:
        ctx.obj = (
            node,
            Firmware.from_hex(
                firmware.read_text(encoding="ascii"),
                firmware_type=firmware_type,
                version=firmware_version,
            ),
        )
    except UnicodeDecodeError as err:
        raise typer.BadParameter(f"{firmware} is not an Intel HEX file.") from err
    except FirmwareError as err:
        raise typer.BadParameter(f"{firmware}: {err}") from err


@cli.command()
def mqtt_gateway(
    ctx: typer.Context,
    host: Annotated[str, typer.Option("--host", "-H", help="Host of the MQTT broker.")],
    port: Annotated[
        int,
        typer.Option("--port", "-p", help="Port of the MQTT broker."),
    ] = 1883,
    in_prefix: Annotated[
        str,
        typer.Option(
            "--in-prefix",
            "-i",
            help="Topic in-prefix to subscribe to at the broker.",
        ),
    ] = "mygateway1-out",
    out_prefix: Annotated[
        str,
        typer.Option(
            "--out-prefix",
            "-o",
            help="Topic out-prefix to publish to at the broker.",
        ),
    ] = "mygateway1-in",
) -> None:
    """Start an MQTT gateway."""

    async def gateway_factory() -> Gateway:
        """Return a gateway."""
        transport = MQTTClient(host, port, in_prefix, out_prefix)
        return Gateway(transport)

    run_gateway(gateway_factory, ctx.obj)


@cli.command()
def serial_gateway(
    ctx: typer.Context,
    port: Annotated[
        str,
        typer.Option("--port", "-p", help="Serial port of the gateway."),
    ],
    baud: Annotated[
        int,
        typer.Option("--baud", "-b", help="Baud rate of the serial connection."),
    ] = 115200,
) -> None:
    """Start a serial gateway."""

    async def gateway_factory() -> Gateway:
        """Return a gateway."""
        transport = SerialTransport(port, baud)
        return Gateway(transport)

    run_gateway(gateway_factory, ctx.obj)


@cli.command()
def tcp_gateway(
    ctx: typer.Context,
    host: Annotated[
        str,
        typer.Option("--host", "-H", help="Host of the TCP connection."),
    ],
    port: Annotated[
        int,
        typer.Option("--port", "-p", help="Port of the TCP connection."),
    ] = 5003,
) -> None:
    """Start a TCP gateway."""

    async def gateway_factory() -> Gateway:
        """Return a gateway."""
        transport = TCPTransport(host, port)
        return Gateway(transport)

    run_gateway(gateway_factory, ctx.obj)
