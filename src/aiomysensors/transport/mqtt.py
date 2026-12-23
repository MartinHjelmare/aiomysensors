"""Provide an MQTT transport."""

from abc import abstractmethod
import asyncio

from aiomysensors.exceptions import InvalidMessageError, TransportFailedError
from aiomysensors.model.message import Message

from . import Transport


class MQTTTransport(Transport):
    """Represent an MQTT transport."""

    def __init__(
        self,
        *,
        in_prefix: str = "mygateway1-out",
        out_prefix: str = "mygateway1-in",
    ) -> None:
        """Set up MQTT transport."""
        self.in_prefix = in_prefix  # prefix for topics gw -> controller
        self.out_prefix = out_prefix  # prefix for topics controller -> gw
        # topic structure:
        # The prefix can also have topic dividers.
        # prefix/node_id/child_id/command/ack/message_type : payload
        self._incoming_messages: asyncio.Queue[Message | Exception] = asyncio.Queue()
        # Connect and disconnect should not overlap.
        self._connection_lock = asyncio.Lock()

    async def connect(self) -> None:
        """Connect the transport.

        If a subscription fails the transport is disconnected again.
        """
        async with self._connection_lock:
            await self._connect()

            # Discard messages and errors from an earlier connection.
            while not self._incoming_messages.empty():
                self._incoming_messages.get_nowait()

            try:
                for command in range(5):
                    await self._subscribe(f"{self.in_prefix}/+/+/{command}/+/+", 0)
            except BaseException:
                await self._disconnect()
                raise

    async def disconnect(self) -> None:
        """Disconnect the transport.

        A read that waits for a message raises TransportFailedError.
        """
        async with self._connection_lock:
            try:
                await self._disconnect()
            finally:
                self._receive_error(TransportFailedError("Transport disconnected."))

    async def read(self) -> Message:
        """Return a received message."""
        received = await self._incoming_messages.get()
        if isinstance(received, Exception):
            raise received
        return received

    async def write(self, message: Message) -> None:
        """Write a message to the transport."""
        topic = (
            f"{self.out_prefix}/{message.node_id}/{message.child_id}/"
            f"{message.command}/{message.ack}/{message.message_type}"
        )

        await self._publish(topic, message.payload, message.ack)

    @abstractmethod
    async def _connect(self) -> None:
        """Connect the transport.

        Raise TransportError if the connection failed.
        """

    @abstractmethod
    async def _disconnect(self) -> None:
        """Disconnect the transport."""

    @abstractmethod
    async def _publish(self, topic: str, payload: str, qos: int) -> None:
        """Publish to topic.

        Raise TransportError if the publish failed.
        """

    @abstractmethod
    async def _subscribe(self, topic: str, qos: int) -> None:
        """Subscribe to topic.

        Raise TransportError if the subscribe failed.
        """

    def _receive(self, topic: str, payload: str) -> None:
        """Receive an MQTT message.

        Call this method when a message is received from the MQTT broker.
        """
        # The prefix can have topic dividers too.
        # Some publishers, for example scripts, add a line end to the payload.
        fields = [*topic.split("/")[-5:], payload.rstrip("\r\n")]
        try:
            message = Message.from_fields(fields)
        except InvalidMessageError as err:
            self._receive_error(err)
        else:
            self._incoming_messages.put_nowait(message)

    def _receive_error(self, error: Exception) -> None:
        """Propagate an Exception raised when receiving an MQTT message.

        Call this method when receiving a message failed.
        """
        self._incoming_messages.put_nowait(error)
