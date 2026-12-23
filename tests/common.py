"""Provide test tools."""

import asyncio
from collections.abc import Callable
from copy import deepcopy
import json
import logging
from pathlib import Path
import re
from types import TracebackType
from typing import Any

from aiomysensors.exceptions import AIOMySensorsError, TransportFailedError
from aiomysensors.model.message import Message
from aiomysensors.transport import Transport, line_to_message, message_to_line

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
    """Represent a mock transport.

    The messages and the writes are lines of the serial protocol.
    """

    def __init__(self, messages: list[str]) -> None:
        """Set up a mock transport."""
        self.messages = messages
        self.writes: list[str] = []

    async def connect(self) -> None:
        """Connect the transport."""

    async def disconnect(self) -> None:
        """Disconnect the transport."""

    async def read(self) -> Message:
        """Return the received message.

        Raise TransportFailedError when there is no message left, as a lost connection.
        """
        if not self.messages:
            raise TransportFailedError("No message left.")
        return line_to_message(self.messages.pop(0))

    async def write(self, message: Message) -> None:
        """Write a message to the transport."""
        self.writes.append(message_to_line(message))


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


class _ErrorHandler(logging.Handler):
    """Collect the errors that are logged."""

    def __init__(self) -> None:
        """Set up the handler."""
        super().__init__(logging.DEBUG)
        self.errors: list[AIOMySensorsError] = []

    def emit(self, record: logging.LogRecord) -> None:
        """Collect the error of a record."""
        if isinstance(record.args, tuple):
            self.errors.extend(
                arg for arg in record.args if isinstance(arg, AIOMySensorsError)
            )


class LogsMessageError:
    """Expect that listen logs one message error and reads on.

    Listen ends when the mock transport has no message left.
    The context manager can be used more than one time, as in a parametrized test.
    """

    def __init__(
        self, error_type: type[AIOMySensorsError], match: str | None = None
    ) -> None:
        """Set up the context manager."""
        self._error_type = error_type
        self._match = match
        self._handler = _ErrorHandler()
        self._level = logging.NOTSET

    def __enter__(self) -> list[AIOMySensorsError]:
        """Collect the errors that are logged."""
        self._handler = _ErrorHandler()
        logger = logging.getLogger("aiomysensors")
        self._level = logger.level
        logger.addHandler(self._handler)
        logger.setLevel(logging.DEBUG)
        return self._handler.errors

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> bool:
        """Check the logged error and the end of listen."""
        logger = logging.getLogger("aiomysensors")
        logger.removeHandler(self._handler)
        logger.setLevel(self._level)
        assert isinstance(exc_value, TransportFailedError), exc_value
        assert str(exc_value) == "No message left."
        errors = self._handler.errors
        assert len(errors) == 1, errors
        assert isinstance(errors[0], self._error_type), errors[0]
        if self._match is not None:
            assert re.search(self._match, str(errors[0])), errors[0]
        return True
