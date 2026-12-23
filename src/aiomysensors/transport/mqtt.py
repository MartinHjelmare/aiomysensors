"""Provide an MQTT transport."""

from abc import abstractmethod
import asyncio

from aiomysensors.exceptions import TransportFailedError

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
        # prefix/node/child/type/ack/subtype : payload
        self._incoming_messages: asyncio.Queue[str | Exception] = asyncio.Queue()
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

    async def read(self) -> str:
        """Return a decoded message."""
        received = await self._incoming_messages.get()
        if isinstance(received, Exception):
            raise received
        return received

    async def write(self, decoded_message: str) -> None:
        """Write a decoded message to the transport."""
        topic, payload, qos = self._parse_message_to_mqtt(decoded_message)

        await self._publish(topic, payload, qos)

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
        self._incoming_messages.put_nowait(self._parse_mqtt_to_message(topic, payload))

    def _receive_error(self, error: Exception) -> None:
        """Propagate an Exception raised when receiving an MQTT message.

        Call this method when receiving a message failed.
        """
        self._incoming_messages.put_nowait(error)

    @staticmethod
    def _parse_mqtt_to_message(topic: str, payload: str) -> str:
        """Parse an MQTT topic and payload.

        Return a decoded message.
        """
        # prefix/node_id/child_id/command/ack/message_type : payload
        # The prefix can have topic dividers too.
        topic_levels = topic.split("/")
        without_prefix = topic_levels[-5:]
        without_prefix.append(payload)

        return ";".join(without_prefix)

    def _parse_message_to_mqtt(self, decoded_message: str) -> tuple[str, str, int]:
        """Parse a decoded message.

        Return an MQTT topic, payload and qos-level as a tuple.
        """
        # "node_id;child_id;command;ack;message_type;payload\n"
        partial_message, _, payload = decoded_message.rstrip().rpartition(";")
        _, _, _, ack, _ = partial_message.split(";")
        partial_topic = partial_message.replace(";", "/")

        # prefix/node_id/child_id/command/ack/message_type : payload
        return f"{self.out_prefix}/{partial_topic}", payload, int(ack)
