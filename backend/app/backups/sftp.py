"""The backup server (DM-228): SFTP, the Panel's own key (``BACKUP_SSH_KEY``,
a file of its passport), the host trusted only by its key (``BACKUP_HOST_KEY``)
-- never a host by name alone. A file is laid as ``<file>.part`` and renamed
once whole: a cut leaves nothing that looks like a backup, and the ``.part``
is taken away. The directory ``.ssh`` of the account is never touched.

``asyncssh`` (the owner's word of 08.12): the program ``sftp`` takes no
stream -- "local /dev/stdin is not a regular file" (measured). Its socket is the
machine's proxy's tunnel (``CONNECT``, the dispatcher's word of 08.12): the
product's networks are internal -- no way out but the proxy."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import asyncssh

from app.config import Settings
from app.ops.connect import tunnel

CHUNK = 1 << 16
KEY_FILE = Path("/run/panel/backup.key")
PROTECTED = ".ssh"


class StoreUnsetError(Exception):
    """No backup server is set in the Panel's passport."""


class StoreError(Exception):
    """The backup server refused or went away; its words."""


@dataclass(frozen=True)
class Where:
    host: str
    port: int
    user: str
    host_key: str
    key_file: Path


def where_of(settings: Settings, key_file: Path | None = None) -> Where:
    if not (settings.backup_host and settings.backup_user and settings.backup_host_key):
        raise StoreUnsetError("no backup server in the Panel's passport")
    return Where(
        settings.backup_host,
        settings.backup_port,
        settings.backup_user,
        settings.backup_host_key.strip(),
        KEY_FILE if key_file is None else key_file,
    )


def _safe(path: str) -> str:
    parts = PurePosixPath(path).parts
    if PROTECTED in parts or ".." in parts or not parts:
        raise StoreError(f"no path of the backups: {path}")
    return path


class Store:
    def __init__(self, sftp: asyncssh.SFTPClient) -> None:
        self._sftp = sftp

    async def put(self, path: str, chunks: AsyncIterator[bytes]) -> int:
        """``chunks`` laid at ``path`` (through ``<path>.part``); its size."""
        path = _safe(path)
        part = path + ".part"
        await self._sftp.makedirs(str(PurePosixPath(path).parent), exist_ok=True)
        size = 0
        try:
            async with self._sftp.open(part, "wb") as remote:
                async for chunk in chunks:
                    await remote.write(chunk)
                    size += len(chunk)
            if await self._sftp.exists(path):
                await self._sftp.remove(path)
            await self._sftp.rename(part, path)
        except BaseException:
            with suppress(Exception):
                await self._sftp.remove(part)
            raise
        return size

    async def get(self, path: str) -> AsyncIterator[bytes]:
        async with self._sftp.open(_safe(path), "rb", encoding=None) as remote:
            while True:
                chunk = await remote.read(CHUNK)
                if not isinstance(chunk, bytes) or not chunk:
                    return
                yield chunk

    async def remove_tree(self, path: str) -> None:
        with suppress(asyncssh.SFTPNoSuchFile):
            await self._sftp.rmtree(_safe(path))

    async def tree(self, path: str) -> list[str]:
        """Every file under ``path``, by its path."""
        found: list[str] = []
        with suppress(asyncssh.SFTPNoSuchFile):
            for entry in await self._sftp.readdir(_safe(path)):
                name = str(entry.filename)
                if name in {".", "..", PROTECTED}:
                    continue
                full = f"{path.rstrip('/')}/{name}"
                if entry.attrs.type == asyncssh.FILEXFER_TYPE_DIRECTORY:
                    found += await self.tree(full)
                else:
                    found.append(full)
        return found


@asynccontextmanager
async def store_of(where: Where) -> AsyncIterator[Store]:
    """The backup server, connected by the Panel's key, its host by its key."""
    known = asyncssh.import_known_hosts(
        f"[{where.host}]:{where.port} {where.host_key}\n"
        if where.port != 22
        else f"{where.host} {where.host_key}\n"
    )
    try:
        # the way out of the Panel's container: the machine's proxy, a tunnel
        # (CONNECT) to the backup server -- the same as git's to GitHub
        sock = await asyncio.to_thread(tunnel, where.host, where.port)
        async with (
            asyncssh.connect(
                where.host,
                port=where.port,
                sock=sock,
                username=where.user,
                client_keys=[str(where.key_file)],
                known_hosts=known,
                agent_path=None,
            ) as connection,
            connection.start_sftp_client() as sftp,
        ):
            yield Store(sftp)
    except (OSError, asyncssh.Error) as error:
        raise StoreError(f"{type(error).__name__}: {error}") from error
