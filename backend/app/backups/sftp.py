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
import re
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
KEY_TYPE = re.compile(r"(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(256|384|521)|ssh-ed448)")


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


def host_key_of(written: str) -> tuple[str, str]:
    """The host's key as the passport writes it -- ``<type> <key>``, or a line
    of known_hosts' form ``<host> <type> <key> [comment]`` (``ssh-keyscan``'s):
    its type and its key, nothing else (DM-228 fix: the line with its host,
    taken whole after another host, made a known_hosts of no key -- asyncssh
    trusted none and asked for any type: the server gave another one)."""
    words = written.split()
    for at, word in enumerate(words[:-1]):
        if KEY_TYPE.fullmatch(word):
            return word, words[at + 1]
    raise StoreUnsetError(
        "BACKUP_HOST_KEY is no host key: <type> <key>, as ssh-keyscan says"
    )


def algorithms_of(key_type: str) -> list[str]:
    """The algorithms of the server's host key the Panel asks for: exactly the
    type of the key it trusts (an RSA key signs by SHA-2 too)."""
    if key_type == "ssh-rsa":
        return ["rsa-sha2-512", "rsa-sha2-256", "ssh-rsa"]
    return [key_type]


def where_of(settings: Settings, key_file: Path | None = None) -> Where:
    if not (settings.backup_host and settings.backup_user and settings.backup_host_key):
        raise StoreUnsetError("no backup server in the Panel's passport")
    key_type, key = host_key_of(settings.backup_host_key)
    return Where(
        settings.backup_host,
        settings.backup_port,
        settings.backup_user,
        f"{key_type} {key}",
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
                # exactly the type of the key the Panel trusts -- the server
                # offers several (DM-228 fix: OpenSSH 7.9 gives three)
                server_host_key_algs=algorithms_of(where.host_key.split()[0]),
                agent_path=None,
            ) as connection,
            connection.start_sftp_client() as sftp,
        ):
            yield Store(sftp)
    except (OSError, asyncssh.Error) as error:
        raise StoreError(f"{type(error).__name__}: {error}") from error
