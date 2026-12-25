# aiomysensors

<p align="center">
  <a href="https://github.com/MartinHjelmare/aiomysensors/actions/workflows/ci.yml?query=branch%3Amain">
    <img src="https://img.shields.io/github/actions/workflow/status/MartinHjelmare/aiomysensors/ci.yml?branch=main&label=CI&logo=github&style=flat-square" alt="CI Status" >
  </a>
  <a href="https://codecov.io/gh/MartinHjelmare/aiomysensors">
    <img src="https://img.shields.io/codecov/c/github/MartinHjelmare/aiomysensors.svg?logo=codecov&logoColor=fff&style=flat-square" alt="Test coverage percentage">
  </a>
</p>
<p align="center">
  <a href="https://github.com/astral-sh/uv">
    <img src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json" alt="uv">
  </a>
  <a href="https://github.com/astral-sh/ruff">
    <img src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json" alt="Ruff">
  </a>
  <a href="https://github.com/j178/prek">
    <img src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/j178/prek/master/docs/assets/badge-v0.json" alt="prek">
  </a>
</p>
<p align="center">
  <a href="https://pypi.org/project/aiomysensors/">
    <img src="https://img.shields.io/pypi/v/aiomysensors.svg?logo=python&logoColor=fff&style=flat-square" alt="PyPI Version">
  </a>
  <img src="https://img.shields.io/pypi/pyversions/aiomysensors.svg?style=flat-square&logo=python&amp;logoColor=fff" alt="Supported Python versions">
  <img src="https://img.shields.io/pypi/l/aiomysensors.svg?style=flat-square" alt="License">
</p>

---

**Source Code**: <a href="https://github.com/MartinHjelmare/aiomysensors" target="_blank">https://github.com/MartinHjelmare/aiomysensors </a>

---

Python asyncio package to connect to MySensors gateways.

## Installation

Install this via pip (or your favourite package manager):

`pip install aiomysensors`

## Example

```py
"""Show a minimal example using aiomysensors."""

import asyncio

from aiomysensors import AIOMySensorsError, Gateway, SerialTransport


async def run_gateway() -> None:
    """Run a serial gateway."""
    port = "/dev/ttyACM0"
    baud = 115200
    transport = SerialTransport(port, baud)

    try:
        async with Gateway(transport) as gateway:
            async for message in gateway.listen():
                print("Message received:", message)
    except AIOMySensorsError as err:
        print("Error:", err)


if __name__ == "__main__":
    try:
        asyncio.run(run_gateway())
    except KeyboardInterrupt:
        pass
```

`listen` skips and logs an invalid message, or a message from a node or child that has not presented itself, and reads the next message. It only ends with an error when the connection fails.

A child stores a set message with each value type of the protocol version, also a value type that the MySensors documentation does not name for the child type. `gateway.protocol.child_value_types` holds the value types that the documentation names for each child type. It is information only.

### Reconnect

The library does not connect again by itself. To keep the gateway running, enter the gateway again after a `TransportError`. With a persistence file, the save on disconnect can also fail with a `PersistenceWriteError`, which then replaces the `TransportError`. The same gateway and transport can be used again, and `gateway.nodes` is kept.

The TCP transport uses TCP keepalive. If a TCP gateway goes away without closing the connection, for example after a power loss, `listen` raises `TransportFailedError` after about 90 seconds.

```py
import asyncio

from aiomysensors import Gateway, TransportError
from aiomysensors.exceptions import PersistenceWriteError


async def run_gateway_forever(gateway: Gateway) -> None:
    """Run a gateway and connect again when the connection fails."""
    while True:
        try:
            async with gateway:
                async for message in gateway.listen():
                    print("Message received:", message)
        except TransportError as err:
            print("Connection failed:", err)
        except PersistenceWriteError as err:
            print("Failed to save the nodes on disconnect:", err)
        await asyncio.sleep(10)
```

### Custom transport

A custom transport is a subclass of `aiomysensors.transport.Transport`. Its `read` returns a `Message` and its `write` takes a `Message`. Use `Message.from_fields` to create a message from the text fields that the transport receives: node id, child id, command, ack, message type and payload. It raises `InvalidMessageError` if the fields are not a message. `read` can let this error through, then `listen` logs it and reads again. Raise `TransportFailedError` when the connection is lost, to end `listen`.

For the line format of the serial protocol, use `line_to_message` and `message_to_line` in `aiomysensors.transport`. To use another MQTT client, subclass `aiomysensors.MQTTTransport`.

### Send messages

Use `send` to send a message, for example to turn on a light:

```py
from aiomysensors.model.message import Message
from aiomysensors.model.const import Command, SetReq

await gateway.send(
    Message(
        node_id=1,
        child_id=0,
        command=Command.set,
        message_type=SetReq.V_STATUS,
        payload="1",
    )
)
```

The enums in `aiomysensors.model.const` hold the types of all protocol versions. `send` raises `InvalidMessageError` for a type that the protocol version of the gateway does not have, for a payload with a line break, and for a stream payload that is not a hex string of at most 25 bytes.

The value in `gateway.nodes` does not change until the node reports the new value. Set `ack=1` in the message to request that the node sends the message back, which also updates the value.

If the node is sleeping, the message is sent when the node wakes up.

The gateway is asked for its protocol version on connect. Messages are validated against version 1.4 until `gateway.protocol_version` is set. Use the config to start with another version, and to send newer message types before the gateway answers:

```py
from aiomysensors import Config, Gateway

gateway = Gateway(transport, Config(protocol_version="2.3"))
```

### Remove a node

A node keeps its children, sketch name, sketch version and battery level when it presents itself again. A child keeps its values when it presents itself again with the same child type. With another child type, the child is replaced and the values are removed.

The MySensors protocol has no message that removes a node or a child. Use `remove_node` or `remove_child` when a node or a child is not used any more:

```py
gateway.remove_node(1)
gateway.remove_child(2, 0)
```

The messages that wait for a sleeping node or child are removed too, and so is the firmware that is assigned to the node. A node or a child that presents itself again is added again.

A new node gets an id above the highest known id. If the node with the highest id is removed, a new node can get the same id. Make sure that the removed node does not run any more.

### Update the firmware of a node

The library can update the firmware of a node over the air. The node needs MYSBootloader, or DualOptiboot and a sketch with `MY_OTA_FIRMWARE_FEATURE`. With DualOptiboot the new sketch needs it too, or the node can't be updated again. MCUboot is not supported, and the gateway itself can't be updated.

Create a `Firmware` from the text of an Intel HEX file and assign it to the node id. Use a file without the bootloader, so not the `with_bootloader` file from the Arduino IDE. The application chooses the firmware type and version, both a number from 0 to 65535. A node installs each firmware that is different from the one that it has, also when the version is lower. Use another version for each new image.

```py
import asyncio
from pathlib import Path

from aiomysensors import Firmware, Gateway


async def update_firmware(gateway: Gateway, node_id: int, path: Path) -> None:
    """Update a node with the firmware in a hex file."""
    text = await asyncio.to_thread(path.read_text)
    firmware = Firmware.from_hex(text, firmware_type=1, version=2)
    gateway.assign_firmware(node_id, firmware)
    await gateway.request_firmware_update(node_id)
```

The node asks for its firmware when it starts, and the library answers while `listen` runs. `request_firmware_update` asks the node to restart, but does nothing while a transfer of the assigned firmware is active. If the library knows that the node is sleeping, the message waits until the node wakes up. Restart the node by hand if it does not hear the message, for example because it sleeps without smart sleep or has no sketch that works, or if its sketch has `MY_DISABLE_REMOTE_RESET`.

Follow the update with `state` and `progress` of `gateway.firmware_updates[node_id]`, for example after each message from the node. The state is `assigned`, `transferring` or `installed`.

A node does not report an error. The state stays `transferring` when a node stops to ask, but `is_active` is then `False` after 10 seconds. The state goes back to `assigned` when the node reports its firmware again. Use `request_firmware_update` to try again, and keep the firmware assigned until it is installed:

- MYSBootloader writes over the old sketch. If it gets no answer during a transfer, it can start a sketch that is only written in part. So do not stop the application or use `unassign_firmware` during a transfer.
- A node with DualOptiboot runs its old sketch until the transfer is complete. After a transfer that failed, it can report the new firmware until it restarts. The library sees most of these cases, but not after a restart of the application, not when the firmware was unassigned and assigned again, and not when the node finds an error at the end. The state `installed` is only certain for a node that has restarted.

The assigned firmware is not in the persistence file. Assign it again when the application starts.

## Command Line Interface

There's a CLI for testing purposes. It needs the `cli` extra, which also installs the MQTT client that the CLI uses:

`pip install aiomysensors[cli]`

```sh
aiomysensors --debug serial-gateway -p /dev/ttyACM0
```

The CLI logs the messages that it receives. Use `--debug`, before the command, to also show debug logs and the log messages from the gateway.

The CLI can also update the firmware of a node, with an Intel HEX file without the bootloader and the node id. Put these options before the command too:

```sh
aiomysensors --firmware sketch.hex --node 5 serial-gateway -p /dev/ttyACM0
```

The CLI asks the node to restart, logs the progress and exits when the node reports the firmware. If the update does not start, restart the node by hand. The exit code is 1 if the connection to the gateway fails. Do not stop the CLI during a transfer, because a node with MYSBootloader can then start a sketch that is only written in part. A node with DualOptiboot can report the new firmware after a transfer that failed. To be sure, restart it and run the command again.

The node stores a firmware type and version, which are both 1 if you do not set `--firmware-type` and `--firmware-version`. Use another version for each new image. See [Update the firmware of a node](#update-the-firmware-of-a-node) for the nodes that are supported.

## Credits

[![Copier](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/copier-org/copier/master/img/badge/badge-grayscale-inverted-border-orange.json)](https://github.com/copier-org/copier)

This package was created with
[Copier](https://copier.readthedocs.io/) and the
[browniebroke/pypackage-template](https://github.com/browniebroke/pypackage-template)
project template.
