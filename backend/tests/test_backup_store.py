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


@pytest.mark.parametrize("kind", ["ssh-ed25519", "ecdsa-sha2-nistp256", "ssh-rsa"])
@pytest.mark.parametrize("form", ["bare", "keyscan"])
def test_the_host_is_trusted_by_the_one_key_the_passport_writes(
    backup_server: Double, kind: str, form: str
) -> None:
    """DM-228 fix: the server offers three keys; the passport writes one --
    bare (``<type> <key>``) or as ``ssh-keyscan`` says it (``<host> <type>
    <key>``). The Panel asks for exactly that type and trusts that key."""
    from app.backups.sftp import host_key_of

    line = backup_server.host_keys[kind]
    written = line if form == "bare" else f"{backup_server.host} {line} comment"
    key_type, key = host_key_of(written)
    where = Where(
        backup_server.host,
        backup_server.port,
        backup_server.user,
        f"{key_type} {key}",
        backup_server.key_file,
    )

    async def scenario() -> None:
        async with store_of(where) as store:
            assert await store.tree("nowhere") == []

    asyncio.run(scenario())


def test_a_written_host_key_of_no_key_is_not_set() -> None:
    from app.backups.sftp import StoreUnsetError, host_key_of

    with pytest.raises(StoreUnsetError):
        host_key_of("5.45.76.50 nothing-of-a-key")


def test_the_passport_s_keyscan_line_is_read_to_its_key(
    backup_server: Double, migrated_db: str
) -> None:
    """The live case of primer.team: BACKUP_HOST_KEY as ssh-keyscan writes it
    (its host first) -- the Panel's place of the backup server holds the type
    and the key only, and the store reaches the server by it."""
    from app.backups.sftp import where_of
    from tests.conftest import settings_for

    settings = settings_for(migrated_db, "redis://127.0.0.1:6379/0")
    line = backup_server.host_keys["ecdsa-sha2-nistp256"]
    for name, value in (
        ("backup_host", backup_server.host),
        ("backup_port", backup_server.port),
        ("backup_user", backup_server.user),
        ("backup_host_key", f"{backup_server.host} {line}"),
    ):
        object.__setattr__(settings, name, value)
    where = where_of(settings, backup_server.key_file)
    assert where.host_key == line

    async def scenario() -> None:
        async with store_of(where) as store:
            assert await store.tree("nowhere") == []

    asyncio.run(scenario())
