"""Test the MQTT client transport."""

import asyncio
from collections.abc import AsyncGenerator, Generator
from unittest.mock import AsyncMock, MagicMock, PropertyMock, call, patch

from aiomqtt import Message as AIOMQTTMessage
from aiomqtt import MqttError
from paho.mqtt.client import MQTTMessage
import pytest

from aiomysensors.exceptions import (
    InvalidMessageError,
    TransportError,
    TransportFailedError,
    TransportReadError,
)
from aiomysensors.model.message import Message
from aiomysensors.transport.mqtt_client import PAHO_MQTT_LOGGER, MQTTClient

HOST = "mqtt.org"
PORT = 1111
IN_PREFIX = "mysensors/test-out"
OUT_PREFIX = "mysensors/test-in"
UUID = 1234
MQTT_CLIENT_ID = f"aiomysensors-{UUID}"


def create_message(
    payload: bytes, topic: str = f"{IN_PREFIX}/0/255/3/0/11"
) -> AIOMQTTMessage:
    """Create a received MQTT message."""
    mqtt_message = MQTTMessage(topic=topic.encode())
    mqtt_message.payload = payload
    return AIOMQTTMessage._from_paho_message(mqtt_message)  # noqa: SLF001


def mock_messages(
    mqtt_client: MagicMock, *items: AIOMQTTMessage | Exception, block: bool = True
) -> None:
    """Mock the messages of the client.

    The iterator raises an item that is an exception.
    After the items it waits forever, as the real client does, unless block is false.
    """

    async def messages() -> AsyncGenerator[AIOMQTTMessage]:
        for item in items:
            if isinstance(item, Exception):
                raise item
            yield item
        if block:
            await asyncio.Event().wait()

    type(mqtt_client).messages = PropertyMock(side_effect=messages)


@pytest.fixture(name="mqtt")
def mqtt_fixture() -> Generator[MagicMock]:
    """Mock the MQTT connection."""
    with patch(
        "aiomysensors.transport.mqtt_client.AsyncioClient",
        autospec=True,
    ) as asyncio_client_class:
        yield asyncio_client_class


@pytest.fixture(name="client_id", autouse=True)
def mqtt_client_id_fixture() -> Generator[str]:
    """Mock the UUID for the client id."""
    with patch("aiomysensors.transport.mqtt_client.uuid.uuid4") as uuid4:
        uuid4.return_value.int = UUID
        yield MQTT_CLIENT_ID


async def test_connect_disconnect(mqtt: AsyncMock, client_id: str) -> None:
    """Test MQTT transport connect and disconnect."""
    transport = MQTTClient(HOST, PORT, IN_PREFIX, OUT_PREFIX)

    await transport.connect()

    assert mqtt.call_count == 1
    assert mqtt.call_args == call(
        HOST,
        PORT,
        identifier=client_id,
        logger=PAHO_MQTT_LOGGER,
        clean_session=True,
    )
    mqtt_client = mqtt.return_value

    assert mqtt_client.__aenter__.call_count == 1

    await transport.disconnect()

    assert mqtt_client.__aexit__.call_count == 1


async def test_connect_failure(mqtt: AsyncMock) -> None:
    """Test MQTT transport connect failure."""
    mqtt_client = mqtt.return_value
    mqtt_client.__aenter__.side_effect = MqttError("Boom")
    transport = MQTTClient(HOST, PORT, IN_PREFIX, OUT_PREFIX)

    with pytest.raises(TransportError):
        await transport.connect()


async def test_disconnect_failure(mqtt: AsyncMock, client_id: str) -> None:
    """Test MQTT transport disconnect failure."""
    mqtt_client = mqtt.return_value
    mqtt_client.__aexit__.side_effect = MqttError("Boom")
    transport = MQTTClient(HOST, PORT, IN_PREFIX, OUT_PREFIX)

    await transport.connect()

    assert mqtt.call_count == 1
    assert mqtt.call_args == call(
        HOST,
        PORT,
        identifier=client_id,
        logger=PAHO_MQTT_LOGGER,
        clean_session=True,
    )

    # Disconnect error should be caught.
    await transport.disconnect()

    assert mqtt_client.__aexit__.call_count == 1


async def test_read_write(mqtt: AsyncMock, client_id: str) -> None:
    """Test MQTT transport read and write."""
    mqtt_client = mqtt.return_value
    topic = f"{IN_PREFIX}/0/255/3/1/11"
    payload = "test"
    mqtt_message = MQTTMessage(topic=topic.encode(encoding="utf-8"))
    mqtt_message.payload = payload.encode()
    msg = AIOMQTTMessage._from_paho_message(mqtt_message)  # noqa: SLF001
    messages = [msg]

    async def mock_messages() -> AsyncGenerator[AIOMQTTMessage]:
        """Mock the messages generator."""
        for message in messages:
            yield message

    type(mqtt_client).messages = PropertyMock(return_value=mock_messages())

    transport = MQTTClient(HOST, PORT, IN_PREFIX, OUT_PREFIX)

    await transport.connect()

    assert mqtt.call_count == 1
    assert mqtt.call_args == call(
        HOST,
        PORT,
        identifier=client_id,
        logger=PAHO_MQTT_LOGGER,
        clean_session=True,
    )

    await asyncio.sleep(0)
    read = await transport.read()
    assert read == Message(0, 255, 3, 1, 11, "test")

    await transport.write(read)
    assert mqtt_client.publish.call_count == 1
    assert mqtt_client.publish.call_args == call(
        f"{OUT_PREFIX}/0/255/3/1/11",
        qos=1,
        retain=False,
        timeout=10,
        payload=payload,
    )

    # Test writing with empty payload
    mqtt_client.publish.reset_mock()

    await transport.write(Message(0, 255, 3, 1, 11))
    assert mqtt_client.publish.call_count == 1
    assert mqtt_client.publish.call_args == call(
        f"{OUT_PREFIX}/0/255/3/1/11",
        qos=1,
        retain=False,
        timeout=10,
    )

    await transport.disconnect()

    assert mqtt_client.__aexit__.call_count == 1


async def test_read_failure(mqtt: AsyncMock, client_id: str) -> None:
    """Test MQTT transport read failure."""
    mqtt_client = mqtt.return_value
    topic = f"{IN_PREFIX}/0/0/0/0/0"
    payload = "test"
    mqtt_message = MQTTMessage(topic=topic.encode(encoding="utf-8"))
    mqtt_message.payload = payload.encode()
    msg = AIOMQTTMessage._from_paho_message(mqtt_message)  # noqa: SLF001
    messages = [msg]

    async def mock_messages() -> AsyncGenerator[AIOMQTTMessage]:
        """Mock the messages generator."""
        for message in messages:
            yield message
            raise MqttError("Boom")

    type(mqtt_client).messages = PropertyMock(return_value=mock_messages())

    transport = MQTTClient(HOST, PORT, IN_PREFIX, OUT_PREFIX)

    await transport.connect()

    assert mqtt.call_count == 1
    assert mqtt.call_args == call(
        HOST,
        PORT,
        identifier=client_id,
        logger=PAHO_MQTT_LOGGER,
        clean_session=True,
    )

    await asyncio.sleep(0)
    read = await transport.read()

    assert read == Message(payload="test")

    with pytest.raises(TransportFailedError):
        await transport.read()

    await transport.disconnect()

    assert mqtt_client.__aexit__.call_count == 1


async def test_write_failure(mqtt: AsyncMock, client_id: str) -> None:
    """Test MQTT transport write failure."""
    mqtt_client = mqtt.return_value
    mqtt_client.publish.side_effect = MqttError("Boom")

    transport = MQTTClient(HOST, PORT, IN_PREFIX, OUT_PREFIX)

    await transport.connect()

    assert mqtt.call_count == 1
    assert mqtt.call_args == call(
        HOST,
        PORT,
        identifier=client_id,
        logger=PAHO_MQTT_LOGGER,
        clean_session=True,
    )

    with pytest.raises(TransportFailedError):
        await transport.write(Message())

    assert mqtt_client.publish.call_count == 1

    await transport.disconnect()

    assert mqtt_client.__aexit__.call_count == 1


async def test_subscribe_failure(mqtt: AsyncMock) -> None:
    """Test MQTT transport subscribe failure."""
    mqtt_client = mqtt.return_value
    mqtt_client.subscribe.side_effect = MqttError("Boom")

    transport = MQTTClient(HOST, PORT, IN_PREFIX, OUT_PREFIX)

    with pytest.raises(TransportError):
        await transport.connect()

    assert mqtt.call_count == 1


async def test_disconnect_while_receiving(mqtt: AsyncMock) -> None:
    """Test disconnect while the client waits for messages."""
    mqtt_client = mqtt.return_value
    mock_messages(mqtt_client, create_message(b"test"))
    transport = MQTTClient(HOST, PORT, IN_PREFIX, OUT_PREFIX)
    tasks_before = asyncio.all_tasks()

    await transport.connect()
    assert await transport.read() == Message(0, 255, 3, 0, 11, "test")
    await transport.disconnect()

    assert mqtt_client.__aexit__.call_count == 1
    assert asyncio.all_tasks() == tasks_before


async def test_disconnect_while_reading(mqtt: AsyncMock) -> None:
    """Test that disconnect ends a read that waits for a message."""
    mock_messages(mqtt.return_value)
    transport = MQTTClient(HOST, PORT, IN_PREFIX, OUT_PREFIX)

    await transport.connect()
    read_task = asyncio.create_task(transport.read())
    await asyncio.sleep(0)
    await transport.disconnect()

    async with asyncio.timeout(1):
        with pytest.raises(TransportFailedError):
            await read_task


@pytest.mark.parametrize("exit_error", [None, MqttError("Boom")])
async def test_disconnect_cancelled(
    mqtt: AsyncMock, exit_error: MqttError | None
) -> None:
    """Test that a cancelled disconnect is cancelled and still cleans up."""
    mqtt_client = mqtt.return_value
    mqtt_client.__aexit__.side_effect = exit_error
    mock_messages(mqtt_client, create_message(b"test"))
    transport = MQTTClient(HOST, PORT, IN_PREFIX, OUT_PREFIX)
    tasks_before = asyncio.all_tasks()

    await transport.connect()
    await transport.read()
    disconnect_task = asyncio.create_task(transport.disconnect())
    await asyncio.sleep(0)
    disconnect_task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await disconnect_task

    assert mqtt_client.__aexit__.call_count == 1
    assert asyncio.all_tasks() == tasks_before


async def test_disconnect_not_connected(mqtt: AsyncMock) -> None:
    """Test disconnect without a connection."""
    mqtt_client = mqtt.return_value
    transport = MQTTClient(HOST, PORT, IN_PREFIX, OUT_PREFIX)

    await transport.disconnect()

    assert mqtt_client.__aexit__.call_count == 0

    await transport.connect()
    await transport.disconnect()
    await transport.disconnect()

    assert mqtt_client.__aexit__.call_count == 1


async def test_connect_twice(mqtt: AsyncMock) -> None:
    """Test connect when already connected."""
    mock_messages(mqtt.return_value, create_message(b"test"))
    transport = MQTTClient(HOST, PORT, IN_PREFIX, OUT_PREFIX)

    await transport.connect()
    await asyncio.sleep(0)

    with pytest.raises(RuntimeError):
        await transport.connect()

    assert mqtt.call_count == 1
    # The received message is still there.
    async with asyncio.timeout(1):
        assert await transport.read() == Message(0, 255, 3, 0, 11, "test")

    await transport.disconnect()


async def test_overlapping_connect(mqtt: AsyncMock) -> None:
    """Test connect and disconnect while a connect is in progress."""
    mqtt_client = mqtt.return_value
    connecting = asyncio.Event()

    async def connect_client() -> MagicMock:
        await connecting.wait()
        return mqtt_client

    mqtt_client.__aenter__.side_effect = connect_client
    transport = MQTTClient(HOST, PORT, IN_PREFIX, OUT_PREFIX)
    connect_task = asyncio.create_task(transport.connect())
    second_connect_task = asyncio.create_task(transport.connect())
    disconnect_task = asyncio.create_task(transport.disconnect())
    await asyncio.sleep(0)

    connecting.set()
    await connect_task
    with pytest.raises(RuntimeError):
        await second_connect_task
    await disconnect_task

    assert mqtt.call_count == 1
    assert mqtt_client.__aexit__.call_count == 1


async def test_connect_while_disconnecting(mqtt: AsyncMock) -> None:
    """Test connect while a disconnect is in progress."""
    mqtt_client = mqtt.return_value
    mock_messages(mqtt_client, create_message(b"test"))
    disconnecting = asyncio.Event()

    async def disconnect_client(*_args: object) -> None:
        await disconnecting.wait()

    mqtt_client.__aexit__.side_effect = disconnect_client
    transport = MQTTClient(HOST, PORT, IN_PREFIX, OUT_PREFIX)
    await transport.connect()

    disconnect_task = asyncio.create_task(transport.disconnect())
    connect_task = asyncio.create_task(transport.connect())
    await asyncio.sleep(0)
    disconnecting.set()
    await disconnect_task
    await connect_task

    async with asyncio.timeout(1):
        assert await transport.read() == Message(0, 255, 3, 0, 11, "test")

    await transport.disconnect()


async def test_connect_failure_close_timeout(mqtt: AsyncMock) -> None:
    """Test that a failed connect does not wait long for the client to close."""
    mqtt_client = mqtt.return_value
    mqtt_client.__aenter__.side_effect = MqttError("Boom")

    async def disconnect_client(*_args: object) -> None:
        await asyncio.Event().wait()

    mqtt_client.__aexit__.side_effect = disconnect_client
    transport = MQTTClient(HOST, PORT, IN_PREFIX, OUT_PREFIX)

    with patch("aiomysensors.transport.mqtt_client.FAILED_CONNECT_CLOSE_TIMEOUT", 0):
        async with asyncio.timeout(1):
            with pytest.raises(TransportError):
                await transport.connect()

    assert mqtt_client.__aexit__.call_count == 1


async def test_connect_cancelled(mqtt: AsyncMock) -> None:
    """Test connect again after a cancelled connect."""
    mqtt_client = mqtt.return_value
    mqtt_client.__aenter__.side_effect = asyncio.CancelledError
    transport = MQTTClient(HOST, PORT, IN_PREFIX, OUT_PREFIX)

    with pytest.raises(asyncio.CancelledError):
        await transport.connect()

    mqtt_client.__aenter__.side_effect = None

    await transport.connect()
    await transport.disconnect()

    assert mqtt_client.__aexit__.call_count == 1


@pytest.mark.usefixtures("mqtt")
async def test_write_not_connected() -> None:
    """Test write without a connection."""
    transport = MQTTClient(HOST, PORT, IN_PREFIX, OUT_PREFIX)

    with pytest.raises(TransportError):
        await transport.write(Message(0, 255, 3, 0, 11, "test"))


async def test_connect_after_connect_failure(mqtt: AsyncMock) -> None:
    """Test connect again after a connect failure."""
    mqtt_client = mqtt.return_value
    mock_messages(mqtt_client, create_message(b"test"))
    mqtt_client.__aenter__.side_effect = MqttError("Boom")
    transport = MQTTClient(HOST, PORT, IN_PREFIX, OUT_PREFIX)

    with pytest.raises(TransportError):
        await transport.connect()

    # The client can hold an open connection.
    assert mqtt_client.__aexit__.call_count == 1

    # Disconnect should not be needed, but it should be possible.
    await transport.disconnect()

    mqtt_client.__aenter__.side_effect = None

    await transport.connect()
    assert await transport.read() == Message(0, 255, 3, 0, 11, "test")
    await transport.disconnect()


async def test_connect_after_subscribe_failure(mqtt: AsyncMock) -> None:
    """Test that a subscribe failure disconnects and that connect works again."""
    mqtt_client = mqtt.return_value
    mock_messages(mqtt_client, create_message(b"test"))
    mqtt_client.subscribe.side_effect = MqttError("Boom")
    transport = MQTTClient(HOST, PORT, IN_PREFIX, OUT_PREFIX)
    tasks_before = asyncio.all_tasks()

    with pytest.raises(TransportError):
        await transport.connect()

    assert mqtt_client.__aexit__.call_count == 1
    assert asyncio.all_tasks() == tasks_before

    mqtt_client.subscribe.side_effect = None

    await transport.connect()
    assert await transport.read() == Message(0, 255, 3, 0, 11, "test")
    await transport.disconnect()

    assert mqtt_client.__aexit__.call_count == 2


async def test_subscribe_topics(mqtt: AsyncMock) -> None:
    """Test the topics that the transport subscribes to."""
    mqtt_client = mqtt.return_value
    transport = MQTTClient(HOST, PORT, IN_PREFIX, OUT_PREFIX)

    await transport.connect()

    assert mqtt_client.subscribe.call_args_list == [
        call(f"{IN_PREFIX}/+/+/{command}/+/+", qos=0, timeout=10)
        for command in range(5)
    ]

    await transport.disconnect()


async def test_read_invalid_payload(mqtt: AsyncMock) -> None:
    """Test that a payload that is not UTF-8 does not stop the transport."""
    mock_messages(mqtt.return_value, create_message(b"\xff"), create_message(b"test"))
    transport = MQTTClient(HOST, PORT, IN_PREFIX, OUT_PREFIX)

    await transport.connect()

    async with asyncio.timeout(1):
        with pytest.raises(TransportReadError) as exc_info:
            await transport.read()

        assert exc_info.value.partial_bytes == b"\xff"
        assert await transport.read() == Message(0, 255, 3, 0, 11, "test")

    await transport.disconnect()


async def test_read_messages_end(mqtt: AsyncMock) -> None:
    """Test that read fails when the client has no more messages."""
    mock_messages(mqtt.return_value, block=False)
    transport = MQTTClient(HOST, PORT, IN_PREFIX, OUT_PREFIX)

    await transport.connect()

    async with asyncio.timeout(1):
        with pytest.raises(TransportFailedError):
            await transport.read()

    await transport.disconnect()


async def test_connect_discards_old_messages(mqtt: AsyncMock) -> None:
    """Test that items from an earlier connection are not read."""
    mqtt_client = mqtt.return_value
    mock_messages(mqtt_client, create_message(b"old"), MqttError("Boom"))
    transport = MQTTClient(HOST, PORT, IN_PREFIX, OUT_PREFIX)

    await transport.connect()
    await asyncio.sleep(0)
    await transport.disconnect()

    mock_messages(mqtt_client, create_message(b"new"))

    await transport.connect()
    assert await transport.read() == Message(0, 255, 3, 0, 11, "new")
    await transport.disconnect()


@pytest.mark.parametrize("payload", ["a;b;c", ";", "text with end space ", "a/b"])
async def test_payload_is_kept(mqtt: AsyncMock, payload: str) -> None:
    """Test that a payload is read and written as it is."""
    mqtt_client = mqtt.return_value
    mock_messages(
        mqtt_client, create_message(payload.encode(), f"{IN_PREFIX}/1/2/1/0/47")
    )
    transport = MQTTClient(HOST, PORT, IN_PREFIX, OUT_PREFIX)
    message = Message(1, 2, 1, 0, 47, payload)

    await transport.connect()
    assert await transport.read() == message
    await transport.write(message)
    await transport.disconnect()

    assert mqtt_client.publish.call_args_list == [
        call(
            f"{OUT_PREFIX}/1/2/1/0/47",
            qos=0,
            retain=False,
            timeout=10,
            payload=payload,
        )
    ]


@pytest.mark.parametrize(
    ("received", "payload"),
    [
        (b"25.0\n", "25.0"),
        (b"25.0\r\n", "25.0"),
        (b"25.0 \n\n", "25.0 "),
        (b"\n", ""),
        (b"a\nb\n", "a\nb"),
    ],
)
async def test_read_strips_line_end(
    mqtt: AsyncMock, received: bytes, payload: str
) -> None:
    """Test that only line ends at the end of a received payload are removed."""
    mock_messages(mqtt.return_value, create_message(received))
    transport = MQTTClient(HOST, PORT, IN_PREFIX, OUT_PREFIX)

    await transport.connect()
    message = await transport.read()
    await transport.disconnect()

    assert message == Message(0, 255, 3, 0, 11, payload)


@pytest.mark.parametrize("topic", [f"{IN_PREFIX}/0/x/3/0/11", "0/255/3"])
async def test_read_not_a_message(mqtt: AsyncMock, topic: str) -> None:
    """Test that a topic that is not a message does not stop the transport."""
    mock_messages(
        mqtt.return_value, create_message(b"test", topic), create_message(b"test")
    )
    transport = MQTTClient(HOST, PORT, IN_PREFIX, OUT_PREFIX)

    await transport.connect()

    async with asyncio.timeout(1):
        with pytest.raises(InvalidMessageError):
            await transport.read()

        assert await transport.read() == Message(0, 255, 3, 0, 11, "test")

    await transport.disconnect()
