"""Test persistence."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import threading
from unittest.mock import patch

import pytest

from aiomysensors import persistence as persistence_module
from aiomysensors.exceptions import PersistenceReadError, PersistenceWriteError
from aiomysensors.model.node import Node
from aiomysensors.persistence import Persistence
from tests.common import read_saved_ids, wait_for, wait_for_saved_ids

NODE_DATA = {"node_id": 1, "node_type": 17, "protocol_version": "2.0"}


@pytest.fixture(name="path")
def path_fixture(tmp_path: Path) -> Path:
    """Return the path of the persistence file."""
    return tmp_path / "persistence.json"


@pytest.fixture(name="nodes")
def nodes_fixture() -> dict[int, Node]:
    """Return the nodes."""
    return {}


@pytest.fixture(name="persistence")
def persistence_fixture(nodes: dict[int, Node], path: Path) -> Persistence:
    """Return the persistence."""
    return Persistence(nodes, str(path))


@pytest.fixture(name="short_interval")
def short_interval_fixture(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the interval of the scheduled saves short."""
    monkeypatch.setattr(persistence_module, "SAVE_INTERVAL", 0.01)


def list_files(folder: Path) -> list[Path]:
    """Return the files in the folder."""
    return list(folder.iterdir())


def add_node(nodes: dict[int, Node], node_id: int = 1) -> None:
    """Add a node."""
    nodes[node_id] = Node(node_id=node_id, node_type=17, protocol_version="2.0")


@pytest.mark.parametrize(
    "persistence_data",
    ["test_aiomysensors_persistence.json", "test_pymysensors_persistence.json"],
    indirect=True,
)
async def test_load(
    nodes: dict[int, Node], path: Path, persistence: Persistence, persistence_data: str
) -> None:
    """Test persistence load."""
    await asyncio.to_thread(path.write_text, persistence_data)

    await persistence.load()

    node = nodes[1]
    assert node.battery_level == 0
    assert not hasattr(node, "heartbeat")
    child = node.children[1]
    assert child.child_id == 1
    assert child.child_type == 38
    assert child.values[49] == "40.741894,-73.989311,12"


async def test_load_no_data(
    nodes: dict[int, Node], path: Path, persistence: Persistence
) -> None:
    """Test load of an empty file."""
    await asyncio.to_thread(path.write_text, "")

    await persistence.load()

    assert not nodes


async def test_load_missing_file(
    nodes: dict[int, Node], path: Path, persistence: Persistence
) -> None:
    """Test that load creates a missing file."""
    await persistence.load()

    assert not nodes
    assert await asyncio.to_thread(path.read_text) == "{}"


async def test_load_os_error(tmp_path: Path) -> None:
    """Test load of a path that can't be read."""
    with pytest.raises(PersistenceReadError):
        await Persistence({}, str(tmp_path)).load()


@pytest.mark.parametrize(
    "content",
    [
        "bad content",
        "[]",
        "null",
        '{"1": []}',
        json.dumps({"1": NODE_DATA, "2": {"node_id": 2}}),
        json.dumps({"1": NODE_DATA, "2": NODE_DATA | {"node_id": "bad"}}),
        json.dumps({"1": NODE_DATA, "2": NODE_DATA | {"children": {"1": {}}}}),
    ],
)
async def test_load_bad_content(
    nodes: dict[int, Node], path: Path, persistence: Persistence, content: str
) -> None:
    """Test that bad content raises and that no node is loaded."""
    await asyncio.to_thread(path.write_text, content)

    with pytest.raises(PersistenceReadError):
        await persistence.load()

    assert not nodes


async def test_save(
    path: Path, persistence: Persistence, persistence_data: str
) -> None:
    """Test persistence save."""
    await asyncio.to_thread(path.write_text, persistence_data)
    await persistence.load()
    await asyncio.to_thread(path.unlink)

    await persistence.save()

    assert await asyncio.to_thread(path.read_text) == persistence_data
    assert await asyncio.to_thread(list_files, path.parent) == [path]


async def test_save_keeps_mode_and_symlink(
    nodes: dict[int, Node], path: Path, tmp_path: Path
) -> None:
    """Test that a save keeps the file mode and a symlink to the file."""
    await asyncio.to_thread(path.write_text, "{}")
    await asyncio.to_thread(path.chmod, 0o640)
    link = tmp_path / "link.json"
    await asyncio.to_thread(link.symlink_to, path)
    add_node(nodes)

    await Persistence(nodes, str(link)).save()

    assert await asyncio.to_thread(link.is_symlink)
    assert await read_saved_ids(path) == {"1"}
    stat = await asyncio.to_thread(path.stat)
    assert stat.st_mode & 0o777 == 0o640


async def test_save_error_keeps_old_file(
    nodes: dict[int, Node], path: Path, persistence: Persistence
) -> None:
    """Test that a failed save keeps the old file and leaves no temporary file."""
    await asyncio.to_thread(path.write_text, "{}")
    add_node(nodes)

    with (
        patch.object(Path, "replace", side_effect=OSError("Boom")),
        pytest.raises(PersistenceWriteError),
    ):
        await persistence.save()

    assert await asyncio.to_thread(path.read_text) == "{}"
    assert await asyncio.to_thread(list_files, path.parent) == [path]


@pytest.mark.usefixtures("short_interval")
async def test_scheduled_save(
    nodes: dict[int, Node], path: Path, persistence: Persistence
) -> None:
    """Test that data is saved at an interval until the stop."""
    await persistence.load()
    await persistence.start()

    for node_id in (1, 2):
        add_node(nodes, node_id)
        expected = {str(saved_id) for saved_id in nodes}
        await wait_for_saved_ids(path, expected)

    await persistence.stop()
    add_node(nodes, 3)
    await asyncio.sleep(0.05)

    assert await read_saved_ids(path) == {"1", "2"}


async def test_stop_saves(
    nodes: dict[int, Node], path: Path, persistence: Persistence
) -> None:
    """Test that stop saves data before the interval has passed."""
    await persistence.load()
    await persistence.start()
    add_node(nodes)

    await persistence.stop()

    assert await read_saved_ids(path) == {"1"}


@pytest.mark.usefixtures("short_interval")
async def test_scheduled_save_error(
    nodes: dict[int, Node],
    path: Path,
    persistence: Persistence,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test that a failed scheduled save is logged and does not stop later saves."""
    await persistence.load()
    add_node(nodes)

    with patch.object(Path, "replace", side_effect=OSError("Boom")):
        await persistence.start()
        await wait_for(lambda: "Failed to write persistence file: Boom" in caplog.text)
        assert await asyncio.to_thread(path.read_text) == "{}"

    await wait_for_saved_ids(path, {"1"})
    await persistence.stop()


async def test_stop_error(nodes: dict[int, Node], persistence: Persistence) -> None:
    """Test that stop raises when the last save fails."""
    add_node(nodes)

    with (
        patch.object(Path, "replace", side_effect=OSError("Boom")),
        pytest.raises(PersistenceWriteError),
    ):
        await persistence.stop()


class SlowWrite:
    """Represent a file write that waits for the test."""

    def __init__(self) -> None:
        """Set up the write."""
        self.started = threading.Event()
        self.finish = threading.Event()
        self._write_file = persistence_module._write_file  # noqa: SLF001

    def __call__(self, path: str, content: str) -> None:
        """Write the file when the test lets the write finish."""
        self.started.set()
        self.finish.wait(5)
        self._write_file(path, content)


@pytest.fixture(name="slow_write")
def slow_write_fixture(monkeypatch: pytest.MonkeyPatch) -> SlowWrite:
    """Make file writes wait for the test."""
    slow_write = SlowWrite()
    monkeypatch.setattr(persistence_module, "_write_file", slow_write)
    return slow_write


@pytest.mark.usefixtures("short_interval")
@pytest.mark.parametrize("cancel_stop", [False, True])
async def test_stop_during_scheduled_save(
    nodes: dict[int, Node],
    path: Path,
    persistence: Persistence,
    slow_write: SlowWrite,
    *,
    cancel_stop: bool,
) -> None:
    """Test that stop waits for a write in progress and saves later changes."""
    await asyncio.to_thread(path.write_text, "{}")
    add_node(nodes)
    await persistence.start()
    await wait_for(slow_write.started.is_set)
    add_node(nodes, 2)
    stop_task = asyncio.create_task(persistence.stop())
    await asyncio.sleep(0.01)
    assert not stop_task.done()

    if cancel_stop:
        stop_task.cancel()
    slow_write.finish.set()
    await asyncio.wait([stop_task])

    assert stop_task.cancelled() is cancel_stop
    await wait_for_saved_ids(path, {"1", "2"})


async def test_cancelled_save_does_not_replace_later_save(
    nodes: dict[int, Node], path: Path, persistence: Persistence, slow_write: SlowWrite
) -> None:
    """Test that a cancelled save can't write old data over new data."""
    add_node(nodes)
    save_task = asyncio.create_task(persistence.save())
    await wait_for(slow_write.started.is_set)
    save_task.cancel()
    add_node(nodes, 2)
    stop_task = asyncio.create_task(persistence.stop())
    await asyncio.sleep(0.01)
    assert not stop_task.done()

    slow_write.finish.set()
    await stop_task

    assert save_task.cancelled()
    assert await read_saved_ids(path) == {"1", "2"}


def test_save_in_progress_when_loop_ends(
    nodes: dict[int, Node], path: Path, persistence: Persistence, slow_write: SlowWrite
) -> None:
    """Test that a save in progress can't replace the save made at loop shutdown."""

    async def run_gateway() -> None:
        """Save a final time when cancelled."""
        try:
            await asyncio.Event().wait()
        finally:
            asyncio.get_running_loop().call_later(0.01, slow_write.finish.set)
            await persistence.stop()

    async def main() -> None:
        """End while a save is in progress."""
        add_node(nodes)
        tasks = [
            asyncio.create_task(run_gateway()),
            asyncio.create_task(persistence.save()),
        ]
        await wait_for(slow_write.started.is_set)
        add_node(nodes, 2)
        assert not any(task.done() for task in tasks)

    asyncio.run(main())

    assert set(json.loads(path.read_text())) == {"1", "2"}


async def test_temporary_file_is_private(
    nodes: dict[int, Node], path: Path, persistence: Persistence
) -> None:
    """Test that the temporary file gets the mode of the old file from the start."""
    await asyncio.to_thread(path.write_text, "{}")
    await asyncio.to_thread(path.chmod, 0o600)
    add_node(nodes)

    with patch.object(persistence_module.shutil, "copymode") as copymode:
        await persistence.save()

    assert copymode.call_count == 1
    stat = await asyncio.to_thread(path.stat)
    assert stat.st_mode & 0o777 == 0o600
