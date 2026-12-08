"""The backup server's store and the encryption of a backup (DM-228): a file
laid through ``.part``, a cut leaving nothing, ``.ssh`` never touched; ``age``
on two recipients as a stream, nothing of it in the clear on the server."""

import asyncio
import subprocess
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from app.backups.crypt import decrypted, encrypted
from app.backups.sftp import StoreError, Where, store_of
from tests.sftp_double import Double

PLAIN = b"PGDMP a database's dump of the test\n" * 4000


def where(double: Double) -> Where:
    return Where(
        double.host, double.port, double.user, double.host_key, double.key_file
    )


async def chunks(data: bytes, cut_at: int | None = None) -> AsyncIterator[bytes]:
    for start in range(0, len(data), 8192):
        if cut_at is not None and start >= cut_at:
            raise ConnectionResetError("the box went away")
        yield data[start : start + 8192]


def keys(tmp: Path) -> tuple[Path, str, Path, str]:
    """Two age identities of the test: the Panel's and the owner's."""
    found = []
    for name in ("panel", "owner"):
        path = tmp / f"{name}.age"
        subprocess.run(["age-keygen", "-o", str(path)], check=True, capture_output=True)
        public = subprocess.run(
            ["age-keygen", "-y", str(path)], check=True, capture_output=True, text=True
        ).stdout.strip()
        found += [path, public]
    return found[0], found[1], found[2], found[3]  # type: ignore[return-value]


def test_a_backup_is_laid_encrypted_and_read_back_by_either_key(
    backup_server: Double,
    tmp_path: Path,
) -> None:
    panel, panel_public, owner, owner_public = keys(tmp_path)

    async def scenario() -> tuple[bytes, bytes]:
        async with store_of(where(backup_server)) as store:
            size = await store.put(
                "alpha/alpha-test/2026-12-08T10:00:00Z/db-app.dump",
                encrypted(chunks(PLAIN), [panel_public, owner_public]),
            )
            assert size > 0
            path = "alpha/alpha-test/2026-12-08T10:00:00Z/db-app.dump"
            by_panel = b"".join([c async for c in decrypted(store.get(path), panel)])
            by_owner = b"".join([c async for c in decrypted(store.get(path), owner)])
            return by_panel, by_owner

    by_panel, by_owner = asyncio.run(scenario())
    assert by_panel == PLAIN and by_owner == PLAIN
    # through the machine's proxy, as on a box: a tunnel to the backup server
    assert backup_server.tunnels
    assert set(backup_server.tunnels) == {f"127.0.0.1:{backup_server.port}"}
    laid = backup_server.root / "alpha/alpha-test/2026-12-08T10:00:00Z/db-app.dump"
    assert laid.exists() and b"PGDMP" not in laid.read_bytes()
    assert laid.read_bytes().startswith(b"age-encryption.org/v1")


def test_a_cut_leaves_nothing_and_ssh_is_never_touched(
    backup_server: Double,
    tmp_path: Path,
) -> None:
    _, panel_public, _, _ = keys(tmp_path)

    async def scenario() -> None:
        async with store_of(where(backup_server)) as store:
            with pytest.raises(ConnectionResetError):
                await store.put(
                    "alpha/alpha-test/t/db-app.dump",
                    encrypted(chunks(PLAIN, cut_at=50000), [panel_public]),
                )
            for path in (".ssh/authorized_keys", "alpha/../.ssh/x"):
                with pytest.raises(StoreError):
                    await store.remove_tree(path)

    asyncio.run(scenario())
    left = [p.name for p in backup_server.root.rglob("*") if p.is_file()]
    assert left == ["authorized_keys"]


def test_a_host_of_another_key_is_never_trusted(
    backup_server: Double,
    tmp_path: Path,
) -> None:
    other = Where(
        backup_server.host,
        backup_server.port,
        backup_server.user,
        "ssh-ed25519 "
        "AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl",
        backup_server.key_file,
    )

    async def scenario() -> None:
        async with store_of(other):
            pass

    with pytest.raises(StoreError):
        asyncio.run(scenario())
