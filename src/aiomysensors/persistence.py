"""Provide persistence."""

import asyncio
from dataclasses import dataclass, field
import json
import logging
import os
from pathlib import Path
import shutil
from uuid import uuid4

from .exceptions import PersistenceReadError, PersistenceWriteError
from .model.node import Node

LOGGER = logging.getLogger(__package__)
SAVE_DELAY = 10


@dataclass
class Persistence:
    """Represent the persistence feature."""

    nodes: dict[int, Node]
    path: str
    _save_lock: asyncio.Lock = field(default_factory=asyncio.Lock, init=False)
    _save_tasks: set[asyncio.Task[None]] = field(default_factory=set, init=False)
    _save_timer: asyncio.TimerHandle | None = field(default=None, init=False)
    _saved_content: str | None = field(default=None, init=False)
    _can_schedule: bool = field(default=False, init=False)

    async def load(self, path: str | None = None) -> None:
        """Load the stored data."""
        path = path or self.path
        self._cancel_timer()

        async with self._save_lock:
            self._saved_content = None

            try:
                read = await asyncio.to_thread(Path(path).read_text)
                data = json.loads(read or "{}")
                nodes = _parse_nodes(data)
            except FileNotFoundError:
                LOGGER.debug("Persistence file missing, creating file: %s", path)
                await self._write(self._serialize_nodes())
            # A missing field is a LookupError.
            except (OSError, ValueError, LookupError) as err:
                raise PersistenceReadError(err) from err
            else:
                self.nodes.update(nodes)
                content = self._serialize_nodes()
                if path == self.path and json.loads(content) == data:
                    self._saved_content = content

        self._can_schedule = True

    async def save(self) -> None:
        """Save data."""
        async with self._save_lock:
            await self._write(self._serialize_nodes())

    def schedule_save(self) -> None:
        """Schedule a save of changed data.

        The gateway calls this when it handles a message. Call it after other changes
        to the nodes, or they are not saved until the next message or the stop.
        Calls made before the scheduled save has started are collected in one save.
        Calls made before the load or after the stop do nothing.
        """
        if self._can_schedule and self._save_timer is None:
            self._save_timer = asyncio.get_running_loop().call_later(
                SAVE_DELAY, self._start_scheduled_save
            )

    async def stop(self) -> None:
        """Stop the scheduled saving of data and save changed data a final time."""
        self._can_schedule = False
        self._cancel_timer()

        try:
            if self._save_tasks:
                await asyncio.wait(self._save_tasks)
        finally:
            await self._save_changes()

    def _cancel_timer(self) -> None:
        """Cancel the timer of the scheduled save."""
        if self._save_timer is not None:
            self._save_timer.cancel()
            self._save_timer = None

    def _start_scheduled_save(self) -> None:
        """Start the scheduled save."""
        self._save_timer = None
        task = asyncio.create_task(self._scheduled_save())
        self._save_tasks.add(task)
        task.add_done_callback(self._save_tasks.discard)

    async def _scheduled_save(self) -> None:
        """Save changed data and log a write error."""
        try:
            await self._save_changes()
        except PersistenceWriteError as err:
            LOGGER.error("%s", err)  # noqa: TRY400

    async def _save_changes(self) -> None:
        """Save data if it has changed since the last save."""
        async with self._save_lock:
            content = self._serialize_nodes()
            if content != self._saved_content:
                await self._write(content)

    def _serialize_nodes(self) -> str:
        """Return the nodes as a JSON string."""
        data = {node.node_id: node.to_dict() for node in self.nodes.values()}
        return json.dumps(data, sort_keys=True, indent=2)

    async def _write(self, content: str) -> None:
        """Write the content to the persistence file."""
        self._saved_content = None
        # Use a future and not a task, since asyncio.run cancels all tasks at the end.
        write_future = asyncio.get_running_loop().run_in_executor(
            None, _write_file, self.path, content
        )
        try:
            await asyncio.shield(write_future)
        except asyncio.CancelledError:
            # The thread can't be cancelled. Wait for it while the lock is held,
            # so that it can't replace the data of a later save.
            await asyncio.wait([write_future])
            raise
        except OSError as err:
            raise PersistenceWriteError(err) from err

        self._saved_content = content


def _parse_nodes(data: object) -> dict[int, Node]:
    """Return the nodes from the stored data."""
    if not isinstance(data, dict):
        msg = f"Expected a JSON object, got {type(data).__name__}"
        raise ValueError(msg)  # noqa: TRY004

    nodes: dict[int, Node] = {}
    for node_data in data.values():
        if not isinstance(node_data, dict):
            msg = f"Expected a JSON object for a node, got {type(node_data).__name__}"
            raise ValueError(msg)  # noqa: TRY004
        node = Node.from_dict(node_data)
        nodes[node.node_id] = node

    return nodes


def _write_file(path: str, content: str) -> None:
    """Replace the file with a new file that holds the content.

    The old file is kept intact if the write fails.
    """
    # Write to the target of a symlink instead of replacing the symlink.
    target = Path(path).resolve()
    temp_file = target.with_name(f"{target.name}.{uuid4().hex}.tmp")

    target_exists = target.exists()
    mode = target.stat().st_mode & 0o777 if target_exists else 0o666

    try:
        # Never let the content be more readable than the old file.
        temp_file.touch(mode=mode, exist_ok=False)
        with temp_file.open("w") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        if target_exists:
            shutil.copymode(target, temp_file)
        temp_file.replace(target)
    except OSError:
        temp_file.unlink(missing_ok=True)
        raise
