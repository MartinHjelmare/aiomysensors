"""Test the protocol package."""

import pytest

from aiomysensors.model.protocol import get_protocol


@pytest.mark.parametrize(
    ("protocol_version", "expected_version"),
    [
        ("0.0", "1.4"),
        ("1.4", "1.4"),
        ("1.4.0", "1.4"),
        ("1.5", "1.5"),
        ("1.5.0", "1.5"),
        ("1.5.4", "1.5"),
        ("1.10", "1.5"),
        ("2.0", "2.0"),
        ("2.0.0", "2.0"),
        ("2.1.0", "2.1"),
        ("2.2", "2.2"),
        ("2.2.0", "2.2"),
        ("2.2.0-beta", "2.2"),
        ("2.3", "2.3"),
        ("2.3.0", "2.3"),
        ("2.3.2", "2.3"),
        ("2.4", "2.3"),
        ("3.0", "2.3"),
        ("9999999999999.0", "2.3"),
    ],
)
def test_get_protocol(protocol_version: str, expected_version: str) -> None:
    """Test get protocol."""
    protocol = get_protocol(protocol_version)

    assert expected_version == protocol.version


@pytest.mark.parametrize(
    "protocol_version", ["", "2", "2.2-beta", "abc", "2.x", "-2.2", "2.-2", "2.2\n"]
)
def test_get_protocol_invalid_version(protocol_version: str) -> None:
    """Test get protocol with an invalid version."""
    with pytest.raises(ValueError, match="Invalid protocol version"):
        get_protocol(protocol_version)
