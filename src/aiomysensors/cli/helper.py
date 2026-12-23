"""Provide CLI helpers."""

import asyncio
from collections.abc import Awaitable, Callable
import logging

from aiomysensors.exceptions import AIOMySensorsError
from aiomysensors.gateway import Gateway
from aiomysensors.model.const import Command, Internal

LOGGER = logging.getLogger("aiomysensors")

GatewayFactory = Callable[[], Awaitable[Gateway]]


def run_gateway(gateway_factory: GatewayFactory) -> None:
    """Run a gateway."""
    LOGGER.info("Starting gateway")
    try:
        asyncio.run(start_gateway(gateway_factory))
    except KeyboardInterrupt:
        pass
    finally:
        LOGGER.info("Exiting CLI")


async def start_gateway(gateway_factory: GatewayFactory) -> None:
    """Start the gateway."""
    gateway = await gateway_factory()

    async with gateway:
        try:
            await handle_gateway(gateway)
        except AIOMySensorsError:
            LOGGER.exception("Error")


async def handle_gateway(gateway: Gateway) -> None:
    """Handle the gateway calls."""
    async for msg in gateway.listen():
        is_log_message = (
            msg.command == Command.internal
            and msg.message_type == Internal.I_LOG_MESSAGE
        )
        level = logging.DEBUG if is_log_message else logging.INFO
        LOGGER.log(level, "Received: %s", msg)
