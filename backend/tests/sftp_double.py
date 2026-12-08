"""The backup server's double (DM-228): a real SFTP server of ``asyncssh`` on
the loopback, in a thread of its own, its files in a directory of the test --
the Panel's store speaks the real protocol to it, by its key, the host by its
key; and the machine's proxy's double -- ``CONNECT`` only, every target it
opened written down (``HTTPS_PROXY`` of the test): the store reaches the
backup server the way it does on a box."""

import asyncio
import threading
from collections.abc import Awaitable, Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import asyncssh
import pytest


@dataclass(frozen=True)
class Double:
    root: Path
    host: str
    port: int
    user: str
    host_key: str  # "ssh-ed25519 AAAA..."
    key_file: Path
    # the targets the proxy's double opened, "host:port"
    tunnels: list[str]
    # DM-228 fix: every host key the server offers, by its type -- three, as
    # the backup server of the owner (OpenSSH 7.9): ed25519, ecdsa, rsa
    host_keys: dict[str, str]


class _Sftp(asyncssh.SFTPServer):
    def __init__(self, chan: asyncssh.SSHServerChannel[bytes], root: Path) -> None:
        super().__init__(chan, chroot=str(root).encode())


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while chunk := await reader.read(65536):
            writer.write(chunk)
            await writer.drain()
    finally:
        writer.close()


def _proxy(
    tunnels: list[str],
) -> Callable[[asyncio.StreamReader, asyncio.StreamWriter], Awaitable[None]]:
    async def handle(
        reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        head = await reader.readuntil(b"\r\n\r\n")
        words = head.split(b"\r\n", 1)[0].split()
        if len(words) < 2 or words[0] != b"CONNECT":
            writer.write(b"HTTP/1.1 405 Method Not Allowed\r\n\r\n")
            writer.close()
            return
        target = words[1].decode()
        tunnels.append(target)
        host, _, port = target.rpartition(":")
        out_reader, out_writer = await asyncio.open_connection(host, int(port))
        writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
        await writer.drain()
        await asyncio.gather(_pipe(reader, out_writer), _pipe(out_reader, writer))

    return handle


@pytest.fixture
def backup_server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Double]:
    root = tmp_path / "backup-server"
    root.mkdir()
    (root / ".ssh").mkdir()
    (root / ".ssh" / "authorized_keys").write_text("the owner's key of entry\n")
    host_key = asyncssh.generate_private_key("ssh-ed25519")
    others = [
        asyncssh.generate_private_key("ecdsa-sha2-nistp256"),
        asyncssh.generate_private_key("ssh-rsa", key_size=2048),
    ]
    client = asyncssh.generate_private_key("ssh-ed25519")
    key_file = tmp_path / "backup.key"
    key_file.write_bytes(client.export_private_key())
    key_file.chmod(0o600)
    authorized = asyncssh.import_authorized_keys(client.export_public_key().decode())
    tunnels: list[str] = []
    loop = asyncio.new_event_loop()
    ready = threading.Event()
    holder: dict[str, object] = {}

    def serve() -> None:
        asyncio.set_event_loop(loop)

        async def start() -> None:
            server = await asyncssh.listen(
                "127.0.0.1",
                0,
                server_host_keys=[*others, host_key],
                authorized_client_keys=authorized,
                sftp_factory=lambda chan: _Sftp(chan, root),
                allow_scp=False,
            )
            holder["server"] = server
            holder["port"] = server.sockets[0].getsockname()[1]
            proxy = await asyncio.start_server(_proxy(tunnels), "127.0.0.1", 0)
            holder["proxy"] = proxy
            holder["proxy_port"] = proxy.sockets[0].getsockname()[1]
            ready.set()

        loop.run_until_complete(start())
        loop.run_forever()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    ready.wait(10)
    port = holder["port"]
    assert isinstance(port, int)
    public = host_key.export_public_key().decode().split()
    line = f"{public[0]} {public[1]}"
    monkeypatch.setenv("HTTPS_PROXY", f"http://127.0.0.1:{holder['proxy_port']}")
    keys = {}
    for key in (host_key, *others):
        kind, data = key.export_public_key().decode().split()[:2]
        keys[kind] = f"{kind} {data}"
    yield Double(root, "127.0.0.1", port, "acc_test", line, key_file, tunnels, keys)

    async def stop() -> None:
        server = holder["server"]
        assert isinstance(server, asyncssh.SSHAcceptor)
        server.close()
        await server.wait_closed()
        proxy = holder["proxy"]
        assert isinstance(proxy, asyncio.Server)
        proxy.close()

    asyncio.run_coroutine_threadsafe(stop(), loop).result(10)
    loop.call_soon_threadsafe(loop.stop)
    thread.join(10)
