"""Provide MySensors protocols."""

from __future__ import annotations

from enum import IntEnum
from functools import cache
from typing import (
    Protocol,
    cast,
)

from awesomeversion import AwesomeVersion

from aiomysensors.model.const import DEFAULT_PROTOCOL_VERSION

from . import protocol_14, protocol_15, protocol_20, protocol_21, protocol_22
from .message_handler import IncomingMessageHandlerBase

PROTOCOL_VERSIONS = {
    DEFAULT_PROTOCOL_VERSION: protocol_14,
    "1.5": protocol_15,
    "2.0": protocol_20,
    "2.1": protocol_21,
    "2.2": protocol_22,
}


class ProtocolType(Protocol):
    """Represent a protocol module type."""

    IncomingMessageHandler: type[IncomingMessageHandlerBase]
    Command: type[IntEnum]
    Presentation: type[IntEnum]
    SetReq: type[IntEnum]
    Internal: type[IntEnum]
    Stream: type[IntEnum]
    INTERNAL_COMMAND_TYPE: int
    NODE_ID_REQUEST_TYPES: set[int]
    STRICT_SYSTEM_COMMAND_TYPES: set[int]
    VALID_COMMAND_TYPES: dict[int, list[IntEnum]]
    VALID_MESSAGE_TYPES: dict[int, set[IntEnum]]
    VALID_SYSTEM_COMMAND_TYPES: set[int]
    VERSION: str


@cache
def get_protocol(protocol_version: str) -> ProtocolType:
    """Return the protocol module for the protocol_version.

    Raise ValueError if the version has no major and minor number.
    """
    requested_version = _get_major_minor(protocol_version)
    module = next(
        (
            PROTOCOL_VERSIONS[_protocol_version]
            for _protocol_version in sorted(PROTOCOL_VERSIONS, reverse=True)
            if requested_version >= _get_major_minor(_protocol_version)
        ),
        protocol_14,
    )
    return cast("ProtocolType", module)


def _get_major_minor(protocol_version: str) -> tuple[int, int]:
    """Return the major and minor number, the patch number is not significant."""
    version = AwesomeVersion(protocol_version)
    major, minor = version.major, version.minor
    if major is None or minor is None:
        raise ValueError(f"Invalid protocol version: {protocol_version!r}")
    return int(major), int(minor)
