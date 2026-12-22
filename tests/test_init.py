"""Test the package."""

import subprocess
import sys


def test_import_without_cli_extra() -> None:
    """Test that the package and its transports import without the cli extra."""
    # A None entry in sys.modules makes the import raise ImportError.
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys\n"
                "sys.modules['aiomqtt'] = None\n"
                "sys.modules['typer'] = None\n"
                "import aiomysensors\n"
                "from aiomysensors.transport.mqtt import MQTTTransport\n"
                "assert aiomysensors.MQTTTransport is MQTTTransport\n"
            ),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
