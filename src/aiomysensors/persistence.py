"""Provide persistence."""

import asyncio
from dataclasses import dataclass, field
import json
import logging
import os
from pathlib import Path
import shutil
import threading
from uuid import uuid4

from mashumaro.exceptions import MissingField

from .exceptions import PersistenceReadError, PersistenceWriteError
from .model.node import Node

LOGGER = logging.getLogger(__package__)
SAVE_INTERVAL = 900


@dataclass
class Persistence:
    """Represent the persistence feature."""

    nodes: dict[int, Node]
    path: str
    _save_task: asyncio.Task[None] | None = field(default=None, init=False)
    _write_lock: threading.Lock = field(default_factory=threading.Lock, init=False)

    async def load(self, path: str | None = None) -> None:
        """Load the stored data."""
        path = path or self.path

        try:
            read = await asyncio.to_thread(Path(path).read_text)
            data = json.loads(read or "{}")
            nodes = [Node.from_dict(node_data) for node_data in data.values()]
        except FileNotFoundError:
            LOGGER.debug("Persistence file missing, creating file: %s", path)
            await self.save()
            return
        # AttributeError is raised if the data is not a JSON object.
        except (AttributeError, MissingField, OSError, ValueError) as err:
            raise PersistenceReadError(err) from err

        self.nodes.update({node.node_id: node for node in nodes})

    async def save(self) -> None:
        """Save data."""
        data = {node.node_id: node.to_dict() for node in self.nodes.values()}
        content = json.dumps(data, sort_keys=True, indent=2)

        try:
            await asyncio.to_thread(self._write, content)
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
        if self._save_task:
            self._save_task.cancel()
            await asyncio.wait([self._save_task])
            self._save_task = None

        await self.save()

    def _write(self, content: str) -> None:
        """Write the content to the persistence file."""
        # The thread of a cancelled save keeps running. Wait for it,
        # so that it can't replace the data of a later save.
        with self._write_lock:
            _write_file(self.path, content)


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
