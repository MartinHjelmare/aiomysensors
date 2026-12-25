"""Provide aiomysensors exceptions."""

from __future__ import annotations

from .model.const import MAX_NODE_ID


class AIOMySensorsError(Exception):
    """Represent a base exception for aiomysensors."""


class MissingNodeError(AIOMySensorsError):
    """Represent a missing node exception."""

    def __init__(self, node_id: int) -> None:
        """Set up error."""
        super().__init__(f"Node {node_id} not found.")
        self.node_id = node_id


class MissingChildError(AIOMySensorsError):
    """Represent a missing child exception."""

    def __init__(self, node_id: int, child_id: int) -> None:
        """Set up error."""
        super().__init__(f"Child {child_id} on node {node_id} not found.")
        self.node_id = node_id
        self.child_id = child_id


class TooManyNodesError(AIOMySensorsError):
    """Represent too many nodes in the network."""

    def __init__(self) -> None:
        """Set up error."""
        super().__init__(f"All {MAX_NODE_ID} node ids are in use.")


class InvalidMessageError(AIOMySensorsError):
    """Represent an invalid message exception."""


class FirmwareError(AIOMySensorsError):
    """Represent an error in a firmware image or in a firmware update."""


class PersistenceError(AIOMySensorsError):
    """Represent a persistence error."""


class PersistenceReadError(PersistenceError):
    """Represent a persistence read error."""

    def __init__(self, err: Exception) -> None:
        """Set up error."""
        super().__init__(f"Failed to read persistence file: {err}")


class PersistenceWriteError(PersistenceError):
    """Represent a persistence write error."""

    def __init__(self, err: Exception) -> None:
        """Set up error."""
        super().__init__(f"Failed to write persistence file: {err}")


class TransportError(AIOMySensorsError):
    """Represent a transport error."""


class TransportReadError(TransportError):
    """The transport failed to read one message.

    The connection is still open and the caller can read again.
    partial_bytes holds the bytes of a line that could not be decoded, if any.
    """

    def __init__(self, error: Exception, partial_bytes: bytes | None = None) -> None:
        """Set up error."""
        message = f"Failed to read from transport: {error}."

        if partial_bytes is not None:
            message = f"{message} Partial bytes read: {partial_bytes!r}"

        super().__init__(message)
        self.partial_bytes = partial_bytes


class TransportFailedError(TransportError):
    """The transport failed.

    The transport can't be used anymore.
    The caller should disconnect and connect again.
    """
