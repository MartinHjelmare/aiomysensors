"""Provide CLI helpers."""

import asyncio
from collections.abc import Awaitable, Callable
import logging

import typer

from aiomysensors.exceptions import AIOMySensorsError
from aiomysensors.gateway import Gateway
from aiomysensors.model.const import GATEWAY_NODE_ID, Command, Internal
from aiomysensors.model.firmware import Firmware, FirmwareUpdateState
from aiomysensors.model.message import Message

LOGGER = logging.getLogger("aiomysensors")

GatewayFactory = Callable[[], Awaitable[Gateway]]
NodeFirmware = tuple[int, Firmware]


def run_gateway(
    gateway_factory: GatewayFactory, node_firmware: NodeFirmware | None = None
) -> None:
    """Run a gateway."""
    LOGGER.info("Starting gateway")
    try:
        asyncio.run(start_gateway(gateway_factory, node_firmware))
    except KeyboardInterrupt:
        pass
    finally:
        LOGGER.info("Exiting CLI")


async def start_gateway(
    gateway_factory: GatewayFactory, node_firmware: NodeFirmware | None = None
) -> None:
    """Start the gateway, and the firmware update of a node."""
    gateway = await gateway_factory()

    async with gateway:
        try:
            if node_firmware:
                await update_firmware(gateway, *node_firmware)
            else:
                await handle_gateway(gateway)
        except AIOMySensorsError as err:
            LOGGER.exception("Error")
            if node_firmware:
                raise typer.Exit(1) from err


async def handle_gateway(gateway: Gateway) -> None:
    """Handle the gateway calls."""
    async for msg in gateway.listen():
        log_message(msg)


async def update_firmware(gateway: Gateway, node_id: int, firmware: Firmware) -> None:
    """Update the firmware of a node, and return when the node reports it."""
    gateway.assign_firmware(node_id, firmware)
    update = gateway.firmware_updates[node_id]
    is_restart_requested = False
    last_status = None

    async for msg in gateway.listen():
        # The node sends a message for each block of the firmware.
        log_message(
            msg, logging.DEBUG if msg.command == Command.stream else logging.INFO
        )

        # A serial gateway can restart when the port opens. Wait until it is ready.
        if (
            not is_restart_requested
            and msg.node_id == GATEWAY_NODE_ID
            and not is_log_message(msg)
            and not update.is_active
        ):
            is_restart_requested = True
            await gateway.request_firmware_update(node_id)
            LOGGER.info(
                "Asked node %s to restart. "
                "Restart it by hand if the update does not start",
                node_id,
            )

        status = (update.state, int(update.progress * 10) * 10)
        if status != last_status:
            LOGGER.info("Firmware update of node %s: %s, %s %%", node_id, *status)
            last_status = status
        if update.state is FirmwareUpdateState.INSTALLED:
            return


def is_log_message(msg: Message) -> bool:
    """Return True if the message is a log message of the gateway."""
    return (
        msg.command == Command.internal and msg.message_type == Internal.I_LOG_MESSAGE
    )


def log_message(msg: Message, level: int = logging.INFO) -> None:
    """Log a received message. A log message of the gateway is always debug."""
    if is_log_message(msg):
        level = logging.DEBUG
    LOGGER.log(level, "Received: %s", msg)
