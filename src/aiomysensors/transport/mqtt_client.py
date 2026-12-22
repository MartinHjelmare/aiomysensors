"""Provide an MQTT client transport that uses aiomqtt.

This module needs the cli extra, which installs aiomqtt.
"""

import asyncio
import contextlib
import logging
import uuid

from aiomqtt import Client as AsyncioClient
from aiomqtt import MqttError

from aiomysensors.exceptions import (
    TransportError,
    TransportFailedError,
    TransportReadError,
)

from .mqtt import MQTTTransport

FAILED_CONNECT_CLOSE_TIMEOUT = 1
PAHO_MQTT_LOGGER = logging.getLogger("paho.mqtt.client")


class MQTTClient(MQTTTransport):
    """Represent an MQTT client."""

    def __init__(
        self,
        host: str,
        port: int = 1883,
        in_prefix: str = "mygateway1-out",
        out_prefix: str = "mygateway1-in",
    ) -> None:
        """Set up client."""
        super().__init__(in_prefix=in_prefix, out_prefix=out_prefix)
        self._host = host
        self._port = port
        self._client: AsyncioClient | None = None
        self._incoming_task: asyncio.Task[None] | None = None

    async def _connect(self) -> None:
        """Connect to the broker.

        Raise TransportError if the connection failed.
        """
        if self._client is not None:
            raise RuntimeError("Client needs to disconnect before connecting again.")

        client = AsyncioClient(
            self._host,
            self._port,
            identifier=f"aiomysensors-{uuid.uuid4().int}",
            logger=PAHO_MQTT_LOGGER,
            clean_session=True,
        )
        try:
            await client.__aenter__()
        except MqttError as err:
            # The connection can still be open, if the broker did not answer.
            # The client then gets no disconnect confirmation, so don't wait long.
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(FAILED_CONNECT_CLOSE_TIMEOUT):
                    await self._close_client(client)
            raise TransportError(f"Failed to connect to broker: {err}") from err

        self._client = client
        self._incoming_task = asyncio.create_task(self._handle_incoming(client))

    async def _disconnect(self) -> None:
        """Disconnect from the broker."""
        if self._client is None or self._incoming_task is None:
            return

        client, self._client = self._client, None
        incoming_task, self._incoming_task = self._incoming_task, None
        incoming_task.cancel()
        try:
            # Unlike awaiting the task, wait does not raise the task's CancelledError,
            # but a cancellation of the caller is still raised.
            await asyncio.wait([incoming_task])
        finally:
            await self._close_client(client)

    @staticmethod
    async def _close_client(client: AsyncioClient) -> None:
        """Close the client."""
        with contextlib.suppress(MqttError):
            await client.__aexit__(None, None, None)

    async def _publish(self, topic: str, payload: str, qos: int) -> None:
        """Publish to topic.

        Raise TransportError if the publish failed.
        """
        if not self._client:
            raise TransportError("Not connected to MQTT broker.")

        params: dict = {"qos": qos, "retain": False, "timeout": 10}
        if payload:
            params["payload"] = payload

        try:
            await self._client.publish(topic, **params)
        except MqttError as err:
            raise TransportFailedError from err

    async def _subscribe(self, topic: str, qos: int) -> None:
        """Subscribe to topic.

        Raise TransportError if the subscribe failed.
        """
        if not self._client:
            raise RuntimeError("Client needs to connect before subscribing.")

        try:
            await self._client.subscribe(topic, qos=qos, timeout=10)
        except MqttError as err:
            raise TransportError from err

    async def _handle_incoming(self, client: AsyncioClient) -> None:
        """Handle incoming messages."""
        try:
            async for message in client.messages:
                try:
                    payload = message.payload.decode()
                except UnicodeDecodeError as err:
                    self._receive_error(TransportReadError(err, message.payload))
                    continue
                self._receive(message.topic.value, payload)
        except MqttError as err:
            self._receive_error(
                TransportFailedError(f"Failed to receive message: {err}"),
            )
        else:
            self._receive_error(
                TransportFailedError("The broker connection stopped sending messages."),
            )
