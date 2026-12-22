"""Provide test tools."""

import asyncio
from collections.abc import Callable
from copy import deepcopy
import json
from pathlib import Path
from typing import Any

from aiomysensors.transport import Transport

NODE_SERIALIZED = {
    "children": {},
    "protocol_version": "2.0",
    "sketch_version": "",
    "node_type": 17,
    "sketch_name": "",
    "node_id": 0,
    "battery_level": None,
    "sleeping": False,
}

DEFAULT_CHILD = {
    "values": {},
    "child_id": 0,
    "child_type": 6,
    "description": "test child 0",
}
DEFAULT_CHILDREN_SERIALIZED = {0: DEFAULT_CHILD}
DEFAULT_NODE_CHILD_SERIALIZED = dict(NODE_SERIALIZED)
DEFAULT_NODE_CHILD_SERIALIZED["children"] = DEFAULT_CHILDREN_SERIALIZED
MOD_CHILD: dict[str, Any] = deepcopy(DEFAULT_CHILD)
MOD_CHILD["values"][0] = "20.0"
CHILDREN_SERIALIZED = {0: MOD_CHILD}

NODE_CHILD_SERIALIZED = dict(NODE_SERIALIZED)
NODE_CHILD_SERIALIZED["children"] = CHILDREN_SERIALIZED
NODE_CHILD_SERIALIZED.update(
    {
        "sketch_version": "1.0.0",
        "sketch_name": "test node 0",
        "battery_level": 100,
    },
)


class MockTransport(Transport):
    """Represent a mock transport."""

    def __init__(self, messages: list[str]) -> None:
        """Set up a mock transport."""
        self.messages = messages
        self.writes: list[str] = []

    async def connect(self) -> None:
        """Connect the transport."""

    async def disconnect(self) -> None:
        """Disconnect the transport."""

    async def read(self) -> str:
        """Return the received message."""
        return self.messages.pop(0)

    async def write(self, decoded_message: str) -> None:
        """Write a decoded message to the transport."""
        self.writes.append(decoded_message)


async def wait_for(condition: Callable[[], bool]) -> None:
    """Wait until the condition is true."""
    async with asyncio.timeout(5):
        while not condition():  # noqa: ASYNC110
            await asyncio.sleep(0.001)


async def read_saved_ids(path: Path) -> set[str]:
    """Return the node ids in the persistence file."""
    return set(json.loads(await asyncio.to_thread(path.read_text)))


async def wait_for_saved_ids(path: Path, node_ids: set[str]) -> None:
    """Wait until the persistence file has the node ids."""
    async with asyncio.timeout(5):
        while await read_saved_ids(path) != node_ids:
            pass
