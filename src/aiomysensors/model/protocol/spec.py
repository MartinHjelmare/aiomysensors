"""Provide the specifications of the MySensors protocol versions."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from enum import IntEnum
from types import MappingProxyType

from aiomysensors.model.const import Command, Internal, Presentation, SetReq, Stream

from . import protocol_14, protocol_20, protocol_22
from .message_handler import IncomingMessageHandlerBase


@dataclass(frozen=True, kw_only=True)
class ProtocolSpec:
    """Represent the specification of a protocol version.

    child_value_types holds the set and req types that the MySensors documentation
    names for each child type. It is information for applications. The library
    accepts each set and req type of the version on each child type.
    """

    version: str
    incoming_message_handler: type[IncomingMessageHandlerBase]
    presentation_types: frozenset[int]
    set_req_types: frozenset[int]
    internal_types: frozenset[int]
    stream_types: frozenset[int]
    child_value_types: Mapping[int, frozenset[int]]

    def get_message_types(self, command: int) -> frozenset[int]:
        """Return the valid message types for a command."""
        return {
            Command.presentation: self.presentation_types,
            Command.set: self.set_req_types,
            Command.req: self.set_req_types,
            Command.internal: self.internal_types,
            Command.stream: self.stream_types,
        }[Command(command)]


def _types_up_to(last: IntEnum) -> frozenset[int]:
    """Return all types of the enum up to and including the last type."""
    return frozenset(member for member in type(last) if member <= last)


def _child_value_types(
    value_types: Mapping[int, Iterable[int]],
) -> Mapping[int, frozenset[int]]:
    """Return a read-only table with the value types for each child type."""
    return MappingProxyType(
        {child_type: frozenset(types) for child_type, types in value_types.items()}
    )


PROTOCOL_14 = ProtocolSpec(
    version="1.4",
    incoming_message_handler=protocol_14.IncomingMessageHandler,
    presentation_types=_types_up_to(Presentation.S_SCENE_CONTROLLER),
    set_req_types=_types_up_to(SetReq.V_CURRENT),
    internal_types=_types_up_to(Internal.I_GATEWAY_READY),
    stream_types=_types_up_to(Stream.ST_IMAGE),
    child_value_types=_child_value_types(
        {
            Presentation.S_DOOR: {SetReq.V_TRIPPED, SetReq.V_ARMED},
            Presentation.S_MOTION: {SetReq.V_TRIPPED, SetReq.V_ARMED},
            Presentation.S_SMOKE: {SetReq.V_TRIPPED, SetReq.V_ARMED},
            Presentation.S_BINARY: {SetReq.V_STATUS, SetReq.V_WATT},
            Presentation.S_DIMMER: {
                SetReq.V_STATUS,
                SetReq.V_PERCENTAGE,
                SetReq.V_WATT,
            },
            Presentation.S_COVER: {
                SetReq.V_UP,
                SetReq.V_DOWN,
                SetReq.V_STOP,
                SetReq.V_PERCENTAGE,
            },
            Presentation.S_TEMP: {SetReq.V_TEMP},
            Presentation.S_HUM: {SetReq.V_HUM},
            Presentation.S_BARO: {SetReq.V_PRESSURE, SetReq.V_FORECAST},
            Presentation.S_WIND: {SetReq.V_WIND, SetReq.V_GUST, SetReq.V_DIRECTION},
            Presentation.S_RAIN: {SetReq.V_RAIN, SetReq.V_RAINRATE},
            Presentation.S_UV: {SetReq.V_UV},
            Presentation.S_WEIGHT: {SetReq.V_WEIGHT, SetReq.V_IMPEDANCE},
            Presentation.S_POWER: {SetReq.V_WATT, SetReq.V_KWH},
            Presentation.S_HEATER: {
                SetReq.V_HVAC_FLOW_STATE,
                SetReq.V_HVAC_SPEED,
                SetReq.V_TEMP,
            },
            Presentation.S_DISTANCE: {SetReq.V_DISTANCE},
            Presentation.S_LIGHT_LEVEL: {SetReq.V_LIGHT_LEVEL},
            Presentation.S_ARDUINO_NODE: set(),
            Presentation.S_ARDUINO_REPEATER_NODE: set(),
            Presentation.S_LOCK: {SetReq.V_LOCK_STATUS},
            Presentation.S_IR: {SetReq.V_IR_SEND, SetReq.V_IR_RECEIVE},
            Presentation.S_WATER: {SetReq.V_FLOW, SetReq.V_VOLUME},
            Presentation.S_AIR_QUALITY: {SetReq.V_LEVEL},
            Presentation.S_CUSTOM: _types_up_to(SetReq.V_CURRENT),
            Presentation.S_DUST: {SetReq.V_LEVEL},
            Presentation.S_SCENE_CONTROLLER: {SetReq.V_SCENE_ON, SetReq.V_SCENE_OFF},
        }
    ),
)

PROTOCOL_15 = replace(
    PROTOCOL_14,
    version="1.5",
    presentation_types=_types_up_to(Presentation.S_MOISTURE),
    set_req_types=_types_up_to(SetReq.V_HVAC_FLOW_MODE),
    internal_types=_types_up_to(Internal.I_NONCE_RESPONSE),
    child_value_types=_child_value_types(
        {
            Presentation.S_DOOR: {SetReq.V_TRIPPED, SetReq.V_ARMED},
            Presentation.S_MOTION: {SetReq.V_TRIPPED, SetReq.V_ARMED},
            Presentation.S_SMOKE: {SetReq.V_TRIPPED, SetReq.V_ARMED},
            Presentation.S_BINARY: {SetReq.V_STATUS, SetReq.V_WATT},
            Presentation.S_DIMMER: {
                SetReq.V_STATUS,
                SetReq.V_PERCENTAGE,
                SetReq.V_WATT,
            },
            Presentation.S_COVER: {
                SetReq.V_UP,
                SetReq.V_DOWN,
                SetReq.V_STOP,
                SetReq.V_PERCENTAGE,
            },
            Presentation.S_TEMP: {SetReq.V_TEMP, SetReq.V_ID, SetReq.V_UNIT_PREFIX},
            Presentation.S_HUM: {SetReq.V_HUM, SetReq.V_UNIT_PREFIX},
            Presentation.S_BARO: {
                SetReq.V_PRESSURE,
                SetReq.V_FORECAST,
                SetReq.V_UNIT_PREFIX,
            },
            Presentation.S_WIND: {
                SetReq.V_WIND,
                SetReq.V_GUST,
                SetReq.V_DIRECTION,
                SetReq.V_UNIT_PREFIX,
            },
            Presentation.S_RAIN: {
                SetReq.V_RAIN,
                SetReq.V_RAINRATE,
                SetReq.V_UNIT_PREFIX,
            },
            Presentation.S_UV: {SetReq.V_UV, SetReq.V_UNIT_PREFIX},
            Presentation.S_WEIGHT: {
                SetReq.V_WEIGHT,
                SetReq.V_IMPEDANCE,
                SetReq.V_UNIT_PREFIX,
            },
            Presentation.S_POWER: {SetReq.V_WATT, SetReq.V_KWH, SetReq.V_UNIT_PREFIX},
            Presentation.S_HEATER: {
                SetReq.V_STATUS,
                SetReq.V_TEMP,
                SetReq.V_HVAC_SETPOINT_HEAT,
                SetReq.V_HVAC_FLOW_STATE,
            },
            Presentation.S_DISTANCE: {SetReq.V_DISTANCE, SetReq.V_UNIT_PREFIX},
            Presentation.S_LIGHT_LEVEL: {
                SetReq.V_LIGHT_LEVEL,
                SetReq.V_LEVEL,
                SetReq.V_UNIT_PREFIX,
            },
            Presentation.S_ARDUINO_NODE: set(),
            Presentation.S_ARDUINO_REPEATER_NODE: set(),
            Presentation.S_LOCK: {SetReq.V_LOCK_STATUS},
            Presentation.S_IR: {SetReq.V_IR_SEND, SetReq.V_IR_RECEIVE},
            Presentation.S_WATER: {
                SetReq.V_FLOW,
                SetReq.V_VOLUME,
                SetReq.V_UNIT_PREFIX,
            },
            Presentation.S_AIR_QUALITY: {SetReq.V_LEVEL, SetReq.V_UNIT_PREFIX},
            Presentation.S_CUSTOM: {
                SetReq.V_VAR1,
                SetReq.V_VAR2,
                SetReq.V_VAR3,
                SetReq.V_VAR4,
                SetReq.V_VAR5,
                SetReq.V_UNIT_PREFIX,
            },
            Presentation.S_DUST: {SetReq.V_LEVEL, SetReq.V_UNIT_PREFIX},
            Presentation.S_SCENE_CONTROLLER: {SetReq.V_SCENE_ON, SetReq.V_SCENE_OFF},
            Presentation.S_RGB_LIGHT: {
                SetReq.V_RGB,
                SetReq.V_WATT,
                SetReq.V_PERCENTAGE,
            },
            Presentation.S_RGBW_LIGHT: {
                SetReq.V_RGBW,
                SetReq.V_WATT,
                SetReq.V_PERCENTAGE,
            },
            Presentation.S_COLOR_SENSOR: {SetReq.V_RGB, SetReq.V_UNIT_PREFIX},
            Presentation.S_HVAC: {
                SetReq.V_STATUS,
                SetReq.V_TEMP,
                SetReq.V_HVAC_SETPOINT_HEAT,
                SetReq.V_HVAC_SETPOINT_COOL,
                SetReq.V_HVAC_FLOW_STATE,
                SetReq.V_HVAC_FLOW_MODE,
                SetReq.V_HVAC_SPEED,
            },
            Presentation.S_MULTIMETER: {
                SetReq.V_VOLTAGE,
                SetReq.V_CURRENT,
                SetReq.V_IMPEDANCE,
                SetReq.V_UNIT_PREFIX,
            },
            Presentation.S_SPRINKLER: {SetReq.V_STATUS, SetReq.V_TRIPPED},
            Presentation.S_WATER_LEAK: {SetReq.V_TRIPPED, SetReq.V_ARMED},
            Presentation.S_SOUND: {
                SetReq.V_LEVEL,
                SetReq.V_TRIPPED,
                SetReq.V_ARMED,
                SetReq.V_UNIT_PREFIX,
            },
            Presentation.S_VIBRATION: {
                SetReq.V_LEVEL,
                SetReq.V_TRIPPED,
                SetReq.V_ARMED,
                SetReq.V_UNIT_PREFIX,
            },
            Presentation.S_MOISTURE: {
                SetReq.V_LEVEL,
                SetReq.V_TRIPPED,
                SetReq.V_ARMED,
                SetReq.V_UNIT_PREFIX,
            },
        }
    ),
)

PROTOCOL_20 = replace(
    PROTOCOL_15,
    version="2.0",
    incoming_message_handler=protocol_20.IncomingMessageHandler,
    presentation_types=_types_up_to(Presentation.S_WATER_QUALITY),
    set_req_types=_types_up_to(SetReq.V_POWER_FACTOR),
    internal_types=_types_up_to(Internal.I_DEBUG),
    child_value_types=_child_value_types(
        {
            **PROTOCOL_15.child_value_types,
            Presentation.S_POWER: {
                SetReq.V_WATT,
                SetReq.V_KWH,
                SetReq.V_VAR,
                SetReq.V_VA,
                SetReq.V_POWER_FACTOR,
                SetReq.V_UNIT_PREFIX,
            },
            Presentation.S_IR: {
                SetReq.V_IR_SEND,
                SetReq.V_IR_RECEIVE,
                SetReq.V_IR_RECORD,
            },
            Presentation.S_CUSTOM: {
                SetReq.V_VAR1,
                SetReq.V_VAR2,
                SetReq.V_VAR3,
                SetReq.V_VAR4,
                SetReq.V_VAR5,
                SetReq.V_CUSTOM,
                SetReq.V_UNIT_PREFIX,
            },
            Presentation.S_INFO: {SetReq.V_TEXT},
            Presentation.S_GAS: {SetReq.V_FLOW, SetReq.V_VOLUME, SetReq.V_UNIT_PREFIX},
            Presentation.S_GPS: {SetReq.V_POSITION},
            Presentation.S_WATER_QUALITY: {
                SetReq.V_TEMP,
                SetReq.V_PH,
                SetReq.V_ORP,
                SetReq.V_EC,
                SetReq.V_STATUS,
                SetReq.V_UNIT_PREFIX,
            },
        }
    ),
)

# Version 2.1 only renames types.
PROTOCOL_21 = replace(PROTOCOL_20, version="2.1")

PROTOCOL_22 = replace(
    PROTOCOL_21,
    version="2.2",
    incoming_message_handler=protocol_22.IncomingMessageHandler,
    internal_types=_types_up_to(Internal.I_POST_SLEEP_NOTIFICATION),
)

PROTOCOL_23 = replace(
    PROTOCOL_22,
    version="2.3",
    stream_types=_types_up_to(Stream.ST_FIRMWARE_RESPONSE_RLE),
)
