"""Provide persistence."""

import asyncio
from contextlib import suppress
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
SAVE_INTERVAL = 900


@dataclass
class Persistence:
    """Represent the persistence feature."""

    nodes: dict[int, Node]
    path: str
    _save_lock: asyncio.Lock = field(default_factory=asyncio.Lock, init=False)
    _save_task: asyncio.Task[None] | None = field(default=None, init=False)

    async def load(self, path: str | None = None) -> None:
        """Load the stored data."""
        path = path or self.path

        try:
            read = await asyncio.to_thread(Path(path).read_text)
            nodes = _parse_nodes(json.loads(read or "{}"))
        except FileNotFoundError:
            LOGGER.debug("Persistence file missing, creating file: %s", path)
            await self.save()
            return
        # A missing field is a LookupError.
        except (OSError, ValueError, LookupError) as err:
            raise PersistenceReadError(err) from err

        self.nodes.update(nodes)

    async def save(self) -> None:
        """Save data."""
        async with self._save_lock:
            data = {node.node_id: node.to_dict() for node in self.nodes.values()}
            content = json.dumps(data, sort_keys=True, indent=2)
            # Use a future, not a task, since asyncio.run cancels all tasks at the end.
            write_future = asyncio.get_running_loop().run_in_executor(
                None, _write_file, self.path, content
            )

            try:
                await asyncio.shield(write_future)
            except asyncio.CancelledError:
                # The thread can't be cancelled. Wait for it while the lock is held,
                # so that it can't replace the data of a later save.
                while not write_future.done():
                    with suppress(asyncio.CancelledError):
                        await asyncio.wait([write_future])
                raise
            except OSError as err:
                raise PersistenceWriteError(err) from err

    async def start(self) -> None:
        """Start the scheduled saving of data."""

        async def save_on_schedule() -> None:
            """Save data at a fixed interval and log write errors."""
            while True:
                await asyncio.sleep(SAVE_INTERVAL)
                try:
                    await self.save()
                except PersistenceWriteError as err:
                    LOGGER.error("%s", err)  # noqa: TRY400

        self._save_task = asyncio.create_task(save_on_schedule())

    async def stop(self) -> None:
        """Stop the scheduled saving of data and save a final time."""
        try:
            if self._save_task:
                self._save_task.cancel()
                await asyncio.wait([self._save_task])
                self._save_task = None
        finally:
            await self.save()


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
