"""Per-document stdio sessions. Only a client label and a timestamp are shared."""
from contextlib import asynccontextmanager, suppress
from hashlib import sha256
import os
from pathlib import Path
import time
from uuid import uuid4


def directory(path):
    key = sha256(os.fsencode(path.resolve())).hexdigest()
    return Path.home() / ".cache" / "sto-editor" / "sessions" / key


def connected(path):
    result = []
    if path:
        for marker in directory(path).glob("*.session"):
            with suppress(OSError, UnicodeError):
                if not marker.is_symlink() and time.time() - marker.stat().st_mtime < 8:
                    result.append(marker.read_text(encoding="utf-8")[:60])
    return sorted(result)


class Session:
    def __init__(self, path, client):
        self.marker = directory(path) / (uuid4().hex + ".session")
        self.client = client
        self.active = False

    async def initialized(self, notification):
        self.active = True
        self.update()

    def update(self):
        if self.active:
            with suppress(OSError):
                self.marker.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                if self.marker.exists():
                    self.marker.touch()
                else:
                    with self.marker.open("x", encoding="utf-8") as stream:
                        stream.write(self.client)

    async def heartbeat(self):
        import anyio
        while True:
            await anyio.sleep(2)
            self.update()

    @asynccontextmanager
    async def lifespan(self, app):
        import anyio
        try:
            async with anyio.create_task_group() as tasks:
                tasks.start_soon(self.heartbeat)
                try:
                    yield {}
                finally:
                    tasks.cancel_scope.cancel()
        finally:
            with suppress(OSError):
                self.marker.unlink(missing_ok=True)
