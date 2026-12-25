# CHANGELOG

<!-- version list -->

## v0.32.1 (2026-12-25)

### Bug Fixes

- Send a waiting restart last when a node wakes up
  ([#625](https://github.com/MartinHjelmare/aiomysensors/pull/625),
  [`caa7e3d`](https://github.com/MartinHjelmare/aiomysensors/commit/caa7e3d5b79c55a5b770300442ad42c3de4502dc))


## v0.32.0 (2026-12-25)

### Bug Fixes

- Refuse to send a stream payload that the gateway can't hold
  ([#622](https://github.com/MartinHjelmare/aiomysensors/pull/622),
  [`99944ec`](https://github.com/MartinHjelmare/aiomysensors/commit/99944ecbd1eaa06f1c0aaf770e8ee74899dd350a))

### Features

- Add a call that starts the firmware update of a node
  ([#623](https://github.com/MartinHjelmare/aiomysensors/pull/623),
  [`c540517`](https://github.com/MartinHjelmare/aiomysensors/commit/c54051712bd45d1bda0ad134f5a2b8b05b7fda03))


## v0.31.0 (2026-12-25)

### Features

- Assign a firmware to a node and answer its firmware requests
  ([#621](https://github.com/MartinHjelmare/aiomysensors/pull/621),
  [`de451c6`](https://github.com/MartinHjelmare/aiomysensors/commit/de451c605ab29003654f3cf4f052a1bb897e3193))


## v0.30.0 (2026-12-25)

### Features

- Add firmware image and firmware message payloads
  ([#619](https://github.com/MartinHjelmare/aiomysensors/pull/619),
  [`2537844`](https://github.com/MartinHjelmare/aiomysensors/commit/2537844039a1304954b25b09531430e25d3f6b84))

### Refactoring

- Remove the reboot flag of a node ([#620](https://github.com/MartinHjelmare/aiomysensors/pull/620),
  [`78ea1d3`](https://github.com/MartinHjelmare/aiomysensors/commit/78ea1d34816930d2fdfc5b0f86a5ec6f721a7376))

### Breaking Changes

- Node.reboot is removed. Send an I_REBOOT message with Gateway.send to reboot a node.


## v0.29.0 (2026-12-25)

### Bug Fixes

- Keep node data and child values when a node presents again
  ([#618](https://github.com/MartinHjelmare/aiomysensors/pull/618),
  [`c8888d2`](https://github.com/MartinHjelmare/aiomysensors/commit/c8888d2034bfc45c26ce8cbadba27134c4d7c525))

### Breaking Changes

- A node presentation no longer removes the children, the sketch name, the sketch version and the
  battery level, and a child presentation with the same type no longer removes the values. Remove a
  node or a child with Gateway.remove_node or Gateway.remove_child.


## v0.28.0 (2026-12-25)

### Features

- Add gateway methods to remove a node and a child
  ([#617](https://github.com/MartinHjelmare/aiomysensors/pull/617),
  [`e20fc0a`](https://github.com/MartinHjelmare/aiomysensors/commit/e20fc0a4fc5739e5492e2e16f782062b884bc6d5))


## v0.27.1 (2026-12-25)

### Bug Fixes

- Accept each value type of the protocol version in a set message
  ([#616](https://github.com/MartinHjelmare/aiomysensors/pull/616),
  [`af6e6c2`](https://github.com/MartinHjelmare/aiomysensors/commit/af6e6c2594a2ce347cd8a87b3729164ba39b428c))


## v0.27.0 (2026-12-23)

### Bug Fixes

- Drop the awesomeversion dependency
  ([#613](https://github.com/MartinHjelmare/aiomysensors/pull/613),
  [`811e99a`](https://github.com/MartinHjelmare/aiomysensors/commit/811e99ae279be1be99b306807eb73a265dab8a2b))

- Set the version only from the gateway and reuse free node ids
  ([#612](https://github.com/MartinHjelmare/aiomysensors/pull/612),
  [`43c53d4`](https://github.com/MartinHjelmare/aiomysensors/commit/43c53d4d627a2111be0495d2f409921c33800e49))

### Features

- Add the --debug option to the CLI
  ([#614](https://github.com/MartinHjelmare/aiomysensors/pull/614),
  [`b13182e`](https://github.com/MartinHjelmare/aiomysensors/commit/b13182e4c5cf12a6df9487f5bbfe9a344a4d2934))


## v0.26.1 (2026-12-23)

### Bug Fixes

- Don't request the version after a cancel or a transport error
  ([#610](https://github.com/MartinHjelmare/aiomysensors/pull/610),
  [`5237199`](https://github.com/MartinHjelmare/aiomysensors/commit/5237199e1d9076d6765013b169cd48b5c1c275fb))

- Time out a TCP connect and clear the streams on disconnect
  ([#611](https://github.com/MartinHjelmare/aiomysensors/pull/611),
  [`851a5e7`](https://github.com/MartinHjelmare/aiomysensors/commit/851a5e758f233ac82769e9a85c09f96c6e1ce2f5))


## v0.26.0 (2026-12-23)

### Features

- Turn on TCP keepalive in the TCP transport
  ([#608](https://github.com/MartinHjelmare/aiomysensors/pull/608),
  [`4f0160b`](https://github.com/MartinHjelmare/aiomysensors/commit/4f0160bd9fa1b3064198e85cc86004d19e5da9fe))


## v0.25.0 (2026-12-23)

### Refactoring

- Exchange messages with the transport in place of lines
  ([#607](https://github.com/MartinHjelmare/aiomysensors/pull/607),
  [`d22b5e3`](https://github.com/MartinHjelmare/aiomysensors/commit/d22b5e3c92e2495a071efe9350baa4ce1a30a683))

### Breaking Changes

- `Transport.read` returns a `Message` and `Transport.write` takes a `Message`, in place of a line
  of text. `Message.from_string` and `Message.to_string` are removed: use `MessageSchema.validate`,
  `Message.from_fields`, and `line_to_message` and `message_to_line` in `aiomysensors.transport`. A
  payload with a line break is not valid: `Gateway.send` raises `InvalidMessageError`, and a
  received one is skipped. A payload that is not a `str` raises `TypeError` from `Gateway.send`.


## v0.24.0 (2026-12-23)

### Refactoring

- Dispatch messages with a table and one handler entry point
  ([#606](https://github.com/MartinHjelmare/aiomysensors/pull/606),
  [`900f73b`](https://github.com/MartinHjelmare/aiomysensors/commit/900f73bd9c4f9f51e160a87069788c1859859441))

### Breaking Changes

- The message handler classes have one entry point, `IncomingMessageHandlerBase.handle`, in place of
  `get_message_handler`. `MessageHandlerBase` and the decorators `handle_missing_protocol_version`
  and `handle_missing_node_child` are removed, and the handler methods return `None`.


## v0.23.0 (2026-12-23)

### Features

- Add protocol 2.3 ([#605](https://github.com/MartinHjelmare/aiomysensors/pull/605),
  [`bd8f493`](https://github.com/MartinHjelmare/aiomysensors/commit/bd8f493b5cc80639f2583c348814b31ca04124bd))


## v0.22.0 (2026-12-23)

### Refactoring

- Make Message immutable and validate integer fields
  ([#604](https://github.com/MartinHjelmare/aiomysensors/pull/604),
  [`b3004ee`](https://github.com/MartinHjelmare/aiomysensors/commit/b3004ee1d56d1917a7a350288d20469e1df640a1))

### Breaking Changes

- `Message` is frozen, so its fields can't be changed after it is created, and it has no `to_dict`
  and `from_dict` methods. The `MessageSchema.validate_*` methods take integers without the `raw_`
  keywords and return `None`. `Message.to_string` and `Gateway.send` no longer convert text fields
  to integers: a text `node_id` or `child_id` raises `TypeError`.


## v0.21.0 (2026-12-23)

### Refactoring

- Use one set of protocol enums and a spec for each version
  ([#603](https://github.com/MartinHjelmare/aiomysensors/pull/603),
  [`5a1a22d`](https://github.com/MartinHjelmare/aiomysensors/commit/5a1a22d4988bf5ca3ae2cd4da4dc56f6736f2317))

### Breaking Changes

- The enums Command, Presentation, SetReq, Internal and Stream moved to aiomysensors.model.const,
  and Gateway.protocol is a ProtocolSpec.


## v0.20.0 (2026-12-23)

### Features

- Keep listen running on message errors
  ([#602](https://github.com/MartinHjelmare/aiomysensors/pull/602),
  [`6d12afd`](https://github.com/MartinHjelmare/aiomysensors/commit/6d12afdce171233e266298d8e57a8770490a38a6))

- Request protocol version on connect and repeat presentation request
  ([#601](https://github.com/MartinHjelmare/aiomysensors/pull/601),
  [`6027d0f`](https://github.com/MartinHjelmare/aiomysensors/commit/6027d0fdb081c33b34a6843292103aaae4da64ff))

### Breaking Changes

- Gateway.listen no longer raises MissingNodeError, MissingChildError, InvalidMessageError,
  TooManyNodesError or TransportReadError. It logs the error and reads the next message. listen only
  ends when the transport fails.


## v0.19.0 (2026-12-23)

### Bug Fixes

- Handle MQTT disconnect, failed connect and invalid payloads
  ([#599](https://github.com/MartinHjelmare/aiomysensors/pull/599),
  [`f264d38`](https://github.com/MartinHjelmare/aiomysensors/commit/f264d38b8e180b774de7a6ec22e068c37e361210))

### Breaking Changes

- MQTTMessageType and ReceivedMessage are removed from aiomysensors.transport.mqtt.
  MQTTClient.disconnect does nothing when the client is not connected. Before, it raised
  RuntimeError. MQTTClient.write raises TransportError when the client is not connected. Before, it
  raised RuntimeError.


## v0.18.0 (2026-12-23)

### Features

- Send internal messages and keep all messages for sleeping nodes
  ([#600](https://github.com/MartinHjelmare/aiomysensors/pull/600),
  [`8468b05`](https://github.com/MartinHjelmare/aiomysensors/commit/8468b05870f73d6ce459c3e49ca13dacbf441007))

### Breaking Changes

- Gateway.send has no message_buffer argument, and the OutgoingMessageHandler classes are removed.


## v0.17.0 (2026-12-22)

### Bug Fixes

- Clean up gateway enter and exit and replace persistence file atomically
  ([#598](https://github.com/MartinHjelmare/aiomysensors/pull/598),
  [`327b00c`](https://github.com/MartinHjelmare/aiomysensors/commit/327b00cd3710505240109d83b0b3ee0ba85abdca))

### Breaking Changes

- The persistence file is replaced instead of written in place, so its folder must be writable.


## v0.16.0 (2026-12-22)

### Bug Fixes

- Raise InvalidMessageError for bad payloads and fix MissingChildError ids
  ([#597](https://github.com/MartinHjelmare/aiomysensors/pull/597),
  [`c5cdf21`](https://github.com/MartinHjelmare/aiomysensors/commit/c5cdf211f9953bda3430350dd6e20ba8225db4df))

### Breaking Changes

- MissingChildError takes node_id and child_id, in that order. Before, it took only child_id.


## v0.15.0 (2026-12-22)

### Bug Fixes

- Handle stream transport read errors and payloads with delimiter
  ([#596](https://github.com/MartinHjelmare/aiomysensors/pull/596),
  [`3acb3d5`](https://github.com/MartinHjelmare/aiomysensors/commit/3acb3d5c37b339703dccdf409c92125881b3cd54))

### Breaking Changes

- The stream transport raises TransportFailedError instead of TransportReadError at end of stream.
  Trailing spaces in the payload of a read message are kept.


## v0.14.0 (2026-12-22)

### Bug Fixes

- Import aiomysensors without aiomqtt
  ([#595](https://github.com/MartinHjelmare/aiomysensors/pull/595),
  [`48c69e5`](https://github.com/MartinHjelmare/aiomysensors/commit/48c69e52492da5d00210242159a8845df45d72e7))

### Documentation

- Update semantic-release commit parsing link
  ([#590](https://github.com/MartinHjelmare/aiomysensors/pull/590),
  [`edc587e`](https://github.com/MartinHjelmare/aiomysensors/commit/edc587e63fc9354efb3d25cf7783559bcab6a64c))

### Breaking Changes

- MQTTClient and PAHO_MQTT_LOGGER can no longer be imported from aiomysensors.transport.mqtt. Import
  them from aiomysensors.transport.mqtt_client.


## v0.13.0 (2026-05-02)

### Features

- Use serialx ([#554](https://github.com/MartinHjelmare/aiomysensors/pull/554),
  [`7d03fad`](https://github.com/MartinHjelmare/aiomysensors/commit/7d03fadf68e2019461606fcb1267e6f2102f71d0))


## v0.12.0 (2026-03-06)

### Chores

- Require Python 3.13 ([#541](https://github.com/MartinHjelmare/aiomysensors/pull/541),
  [`6ff6c29`](https://github.com/MartinHjelmare/aiomysensors/commit/6ff6c29dc4969b4ed1993b7f04c27a89c83acad2))

### Breaking Changes

- Drop support for Python 3.12


## v0.11.0 (2025-08-10)

### Features

- Improve valid command types ([#517](https://github.com/MartinHjelmare/aiomysensors/pull/517),
  [`ae22fe6`](https://github.com/MartinHjelmare/aiomysensors/commit/ae22fe6d7f0af2efa5dcfb379fcb2cb733a580a0))

### Breaking Changes

- VALID_COMMAND_TYPES is now a dict with sets as values instead of a dict with lists as values.


## v0.10.0 (2025-08-10)

### Features

- Validate child set value ([#516](https://github.com/MartinHjelmare/aiomysensors/pull/516),
  [`ce4e038`](https://github.com/MartinHjelmare/aiomysensors/commit/ce4e038255c5c0b47e7d1b8b432ff17c53822549))

### Breaking Changes

- Replace Node.set_child_value with Child.set_value


## v0.9.0 (2025-08-09)

### Features

- Remove node heartbeat attribute ([#510](https://github.com/MartinHjelmare/aiomysensors/pull/510),
  [`a8a3f3c`](https://github.com/MartinHjelmare/aiomysensors/commit/a8a3f3c5a2ebdfe5d47a0a3fcbfa9b99c81b996c))

### Breaking Changes

- Remove the node heartbeat attribute. The MySensors protocol doesn't require the heartbeat message
  payload to have a specific meaning. It's not possible to use the payload as part of the node
  state.


## v0.8.0 (2025-08-09)

### Features

- Make node battery level optional ([#509](https://github.com/MartinHjelmare/aiomysensors/pull/509),
  [`a694d62`](https://github.com/MartinHjelmare/aiomysensors/commit/a694d6267badc3269624a34f4b9c3c9a11c65c7a))

### Breaking Changes

- The node battery level is now optional, and by default has the value `None`.


## v0.7.1 (2025-08-08)

### Bug Fixes

- Use pyserial-asyncio-fast ([#508](https://github.com/MartinHjelmare/aiomysensors/pull/508),
  [`f8da7d7`](https://github.com/MartinHjelmare/aiomysensors/commit/f8da7d74d963981fd169290ce2bc7205d668f2d4))


## v0.7.0 (2025-08-08)

### Features

- Validate message type based on command
  ([#506](https://github.com/MartinHjelmare/aiomysensors/pull/506),
  [`3b84a2b`](https://github.com/MartinHjelmare/aiomysensors/commit/3b84a2bb86794c5a5031e359d8c1a105b0ccb43d))


## v0.6.1 (2025-03-19)

### Bug Fixes

- Clarify command validation error message
  ([#483](https://github.com/MartinHjelmare/aiomysensors/pull/483),
  [`539e930`](https://github.com/MartinHjelmare/aiomysensors/commit/539e930f71de62180d133c0fcf8b5d771eb6a5a9))


## v0.6.0 (2025-03-17)

### Features

- Use mashumaro for Node model ([#482](https://github.com/MartinHjelmare/aiomysensors/pull/482),
  [`264d034`](https://github.com/MartinHjelmare/aiomysensors/commit/264d034d8a37829dfdd5d4abb4433fe6e603bdaf))

### Breaking Changes

- The `Node` and `Child` classes now require only keyword arguments.


## v0.5.0 (2025-03-16)

### Features

- Use mashumaro for Message model ([#481](https://github.com/MartinHjelmare/aiomysensors/pull/481),
  [`9b9b748`](https://github.com/MartinHjelmare/aiomysensors/commit/9b9b748fc68b27f9361df1fda9172d75b32f73c0))


## v0.4.14 (2025-01-04)

### Bug Fixes

- **deps**: Update dependency marshmallow to v3.23.3
  ([`28686d9`](https://github.com/MartinHjelmare/aiomysensors/commit/28686d91117eb8d50e4f9e8f78b0a24dceac62e4))


## v0.4.13 (2024-12-19)

### Bug Fixes

- **deps**: Update dependency marshmallow to v3.23.2
  ([`08676de`](https://github.com/MartinHjelmare/aiomysensors/commit/08676de5e6c0e5e74c122a7ac1fe9e1ef4e93d34))


## v0.4.12 (2024-12-04)

### Bug Fixes

- **deps**: Update dependency typer to v0.15.1
  ([`ba0db9f`](https://github.com/MartinHjelmare/aiomysensors/commit/ba0db9fd04b2f3871dc2b45c56b3a8f7dabaa130))


## v0.4.11 (2024-12-03)

### Bug Fixes

- **deps**: Update dependency typer to ^0.15.0
  ([`4c77e8e`](https://github.com/MartinHjelmare/aiomysensors/commit/4c77e8e97e90a4ca62409d3acdf5c9f2f114cb9f))


## v0.4.10 (2024-11-29)

### Bug Fixes

- **deps**: Update dependency typer to ^0.14.0
  ([`bc56f8b`](https://github.com/MartinHjelmare/aiomysensors/commit/bc56f8bc19f07634ba035f071bd7aeb280bb29a9))


## v0.4.9 (2024-11-19)

### Bug Fixes

- **deps**: Update dependency typer to v0.13.1
  ([`7aa90d1`](https://github.com/MartinHjelmare/aiomysensors/commit/7aa90d1f188cb4fb65ef15653412698fd033d15c))


## v0.4.8 (2024-11-08)

### Bug Fixes

- **deps**: Update dependency typer to ^0.13.0
  ([`9e8e69b`](https://github.com/MartinHjelmare/aiomysensors/commit/9e8e69b096d3cf464d3f7b90f06c7b763e58a6fa))


## v0.4.7 (2024-11-02)

### Bug Fixes

- **deps**: Update dependency rich to v13.9.4
  ([`b5e57ce`](https://github.com/MartinHjelmare/aiomysensors/commit/b5e57cedffd0a46ec1bbf9de077d7d302ca68520))


## v0.4.6 (2024-11-01)

### Bug Fixes

- **deps**: Update dependency marshmallow to v3.23.1
  ([`937d50d`](https://github.com/MartinHjelmare/aiomysensors/commit/937d50d000542ee25e060dffaf15eb169689e6fd))


## v0.4.5 (2024-10-22)

### Bug Fixes

- **deps**: Update dependency rich to v13.9.3
  ([`5f79fed`](https://github.com/MartinHjelmare/aiomysensors/commit/5f79fed0dfb5f972f85105d26df5d5196db41b50))


## v0.4.4 (2024-10-18)

### Bug Fixes

- **deps**: Update dependency marshmallow to v3.23.0
  ([`0f2c6d2`](https://github.com/MartinHjelmare/aiomysensors/commit/0f2c6d2a312b77f4461d3931cde73921d091cab0))


## v0.4.3 (2024-10-04)

### Bug Fixes

- **deps**: Update dependency rich to v13.9.2
  ([`2278895`](https://github.com/MartinHjelmare/aiomysensors/commit/22788958f7e9746bcf1ed5fdd08925e636e5066f))


## v0.4.2 (2024-10-01)

### Bug Fixes

- **deps**: Update dependency rich to v13.9.1
  ([`3bd2377`](https://github.com/MartinHjelmare/aiomysensors/commit/3bd2377cee1f5d0f9709376a273db4dd8fe9759a))


## v0.4.1 (2024-09-20)

### Bug Fixes

- **deps**: Update dependency typer to ^0.12.0
  ([`aa45610`](https://github.com/MartinHjelmare/aiomysensors/commit/aa456100670a24f9d16f7d52b428c5ce7043a3f4))


## v0.4.0 (2024-09-20)

### Chores

- Copier copy ([#454](https://github.com/MartinHjelmare/aiomysensors/pull/454),
  [`2398fc7`](https://github.com/MartinHjelmare/aiomysensors/commit/2398fc7980a87054311cd90c9da2e485ef96937e))

### Breaking Changes

- Drop support for python 3.9, 3.10 and 3.11


## v0.3.19 (2024-08-20)

### Bug Fixes

- **deps**: Update dependency marshmallow to v3.22.0
  ([`d5d2b5a`](https://github.com/MartinHjelmare/aiomysensors/commit/d5d2b5a7540c3a68b9f57c1f6250794b57b19261))


## v0.3.18 (2024-06-24)

### Bug Fixes

- **deps**: Update dependency aiofiles to v24
  ([#446](https://github.com/MartinHjelmare/aiomysensors/pull/446),
  [`4025a64`](https://github.com/MartinHjelmare/aiomysensors/commit/4025a640939022c2a14d224d1c534aa48f205bab))


## v0.3.17 (2024-06-24)

### Bug Fixes

- **deps**: Update dependency awesomeversion to v24.6.0
  ([`dfe7c88`](https://github.com/MartinHjelmare/aiomysensors/commit/dfe7c880f86948ed5fd63a2469e4e6c74c96bd76))


## v0.3.16 (2024-06-06)

### Bug Fixes

- **deps**: Update dependency marshmallow to v3.21.3
  ([`6249388`](https://github.com/MartinHjelmare/aiomysensors/commit/62493885b231a54053b489ace6f7b591f90655d6))


## v0.3.15 (2024-05-02)

### Bug Fixes

- **deps**: Update dependency marshmallow to v3.21.2
  ([`b89a274`](https://github.com/MartinHjelmare/aiomysensors/commit/b89a274034c54cad4f2f2400cb461331f9117f0f))


## v0.3.14 (2024-03-05)

### Bug Fixes

- **deps**: Update dependency marshmallow to v3.21.1
  ([`9e22543`](https://github.com/MartinHjelmare/aiomysensors/commit/9e225433f36f17dc8fcaddd7ff2d6aaa7388bc30))


## v0.3.13 (2024-02-27)

### Bug Fixes

- **deps**: Update dependency marshmallow to v3.21.0
  ([`baba520`](https://github.com/MartinHjelmare/aiomysensors/commit/baba52056d21a7b813766174f5762f05f7dac516))


## v0.3.12 (2024-02-06)

### Bug Fixes

- **deps**: Update dependency awesomeversion to v24
  ([#435](https://github.com/MartinHjelmare/aiomysensors/pull/435),
  [`ad6b60d`](https://github.com/MartinHjelmare/aiomysensors/commit/ad6b60d3ef1544173eacaa6883a3c3af0ad0fa3e))


## v0.3.11 (2024-01-10)

### Bug Fixes

- **deps**: Update dependency marshmallow to v3.20.2
  ([`6057377`](https://github.com/MartinHjelmare/aiomysensors/commit/60573771a5e7f86cfc5fc02ca380fd1ed0958102))


## v0.3.10 (2023-11-07)

### Bug Fixes

- **deps**: Update dependency awesomeversion to v23.11.0
  ([`3dd7e5f`](https://github.com/MartinHjelmare/aiomysensors/commit/3dd7e5fcca3c3a1bfd2f97610974da31485b84e1))


## v0.3.9 (2023-03-17)

### Bug Fixes

- **deps**: Update dependency marshmallow to v3.19.0
  ([`fd9f923`](https://github.com/MartinHjelmare/aiomysensors/commit/fd9f923f8fb16f214cbd644e63fee0827ee7683a))


## v0.3.8 (2023-03-17)

### Bug Fixes

- **deps**: Update dependency awesomeversion to v22.9.0
  ([`291ed1d`](https://github.com/MartinHjelmare/aiomysensors/commit/291ed1df79b5279b83eb2b9baa1662af00c066c1))


## v0.3.7 (2023-03-16)

### Bug Fixes

- **deps**: Update dependency asyncio-mqtt to v0.16.1
  ([`cad4fbe`](https://github.com/MartinHjelmare/aiomysensors/commit/cad4fbe500784ec394a828343ac332ffe582061a))


## v0.3.6 (2023-02-09)

### Bug Fixes

- **deps**: Update dependency aiofiles to v23
  ([#391](https://github.com/MartinHjelmare/aiomysensors/pull/391),
  [`9799fa1`](https://github.com/MartinHjelmare/aiomysensors/commit/9799fa11aa9c827305652f5e8f115b98c1946bb5))


## v0.3.5 (2022-12-06)

### Bug Fixes

- **deps**: Update dependency asyncio-mqtt to ^0.16
  ([`fed8cc3`](https://github.com/MartinHjelmare/aiomysensors/commit/fed8cc3786e2459b7fce545536ccb8f8c3cbf66e))


## v0.3.4 (2022-11-28)

### Bug Fixes

- **deps**: Update dependency asyncio-mqtt to ^0.15
  ([`fe9eee3`](https://github.com/MartinHjelmare/aiomysensors/commit/fe9eee3cf958b77e28d4f7310b457da78d9b486f))


## v0.3.3 (2022-11-12)

### Bug Fixes

- **deps**: Update dependency asyncio-mqtt to ^0.14
  ([`a8c40a4`](https://github.com/MartinHjelmare/aiomysensors/commit/a8c40a400052f65a3f9df57c54e5adad068d102a))


## v0.3.2 (2022-10-16)

### Bug Fixes

- **deps**: Update dependency asyncio-mqtt to ^0.13
  ([`3947c1a`](https://github.com/MartinHjelmare/aiomysensors/commit/3947c1a81cff32975ca4c8b240025f0c23577cf5))


## v0.3.1 (2022-09-04)

### Bug Fixes

- **deps**: Update dependency aiofiles to v22
  ([#364](https://github.com/MartinHjelmare/aiomysensors/pull/364),
  [`136a7b1`](https://github.com/MartinHjelmare/aiomysensors/commit/136a7b133c871001043dd93ae975b6d3a89ecd84))


## v0.3.0 (2022-07-30)

### Features

- Deduplicate presentation requests
  ([#357](https://github.com/MartinHjelmare/aiomysensors/pull/357),
  [`9666fef`](https://github.com/MartinHjelmare/aiomysensors/commit/9666fefc9e3bcf6301461ebbc333a5a4439d9454))


## v0.2.1 (2022-07-29)


## v0.2.0 (2022-07-28)


## v0.1.0 (2021-01-02)

- Initial Release
