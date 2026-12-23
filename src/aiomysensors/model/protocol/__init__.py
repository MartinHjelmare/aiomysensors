"""Provide MySensors protocols."""

from __future__ import annotations

import re

from aiomysensors.model.const import DEFAULT_PROTOCOL_VERSION

from .spec import (
    PROTOCOL_14,
    PROTOCOL_15,
    PROTOCOL_20,
    PROTOCOL_21,
    PROTOCOL_22,
    PROTOCOL_23,
    ProtocolSpec,
)

__all__ = [
    "DEFAULT_PROTOCOL_VERSION",
    "PROTOCOL_VERSIONS",
    "ProtocolSpec",
    "get_protocol",
]

# The major and minor number, and optionally more after a dot.
VERSION_PATTERN = re.compile(r"(\d+)\.(\d+)(\..*)?", re.ASCII)

PROTOCOL_VERSIONS = {
    protocol.version: protocol
    for protocol in (
        PROTOCOL_14,
        PROTOCOL_15,
        PROTOCOL_20,
        PROTOCOL_21,
        PROTOCOL_22,
        PROTOCOL_23,
    )
}


def get_protocol(protocol_version: str) -> ProtocolSpec:
    """Return the protocol specification for the protocol_version.

    Raise ValueError if the version has no major and minor number.
    """
    requested_version = _get_major_minor(protocol_version)
    return next(
        (
            PROTOCOL_VERSIONS[_protocol_version]
            for _protocol_version in sorted(PROTOCOL_VERSIONS, reverse=True)
            if requested_version >= _get_major_minor(_protocol_version)
        ),
        PROTOCOL_14,
    )


def _get_major_minor(protocol_version: str) -> tuple[int, int]:
    """Return the major and minor number, the patch number is not significant."""
    match = VERSION_PATTERN.fullmatch(protocol_version)
    if match is None:
        raise ValueError(f"Invalid protocol version: {protocol_version!r}")
    return int(match[1]), int(match[2])
