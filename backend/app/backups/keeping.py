"""What the Panel does with the backups by itself (DM-228, the owner's word of
03.12): the rule of keeping, the backups left half, the Panel's own copy, and
"re-read the backup server".

- **The rule of keeping** -- for each server (and the Panel): the newest
  backup of each of the last 7 days, of each of the last 4 weeks, of each of
  the last 3 months stay; the rest is taken off the backup server and marked
  ``pruned``. A server's only complete backup is never taken.
- **Half a backup** -- ``receiving`` for longer than a day: its files go, its
  row too (it was never shown).
- **The Panel's own copy** -- its database (``pg_dump -Fc``), passports and
  secrets in it (each value sealed already), encrypted by the same two keys,
  laid in ``panel/<moment>/`` with its manifest; daily, and by a button.
- **Re-read** -- a backup laid on the backup server by hand (the manual way):
  its ``manifest.json``, decrypted, checked against the machine's form, taken
  into the account as complete, if its server is of the Panel.
"""

import asyncio
import hashlib
import json
import uuid
from collections.abc import AsyncIterator, Iterable, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pridem.backup import BackupManifest
from pydantic import ValidationError
from sqlalchemy import select

from app.backups.crypt import CryptError, decrypted, encrypted
from app.backups.models import Backup, BackupFile
from app.backups.sftp import Store, StoreError, StoreUnsetError, store_of, where_of
from app.core.state import Core
from app.projects.models import Project, Server

DAYS, WEEKS, MONTHS = 7, 4, 3
HALF_AFTER = timedelta(days=1)
PANEL_EVERY = timedelta(days=1)
MANIFEST = "manifest.json"


def kept(made: Sequence[tuple[str, datetime]], now: datetime) -> set[str]:
    """The backups the rule keeps, of one owner: the newest of each of the
    last ``DAYS`` days, ``WEEKS`` weeks and ``MONTHS`` months -- and always the
    newest of all (an only backup is never taken)."""
    newest_first = sorted(made, key=lambda item: item[1], reverse=True)
    keep: set[str] = set()
    if newest_first:
        keep.add(newest_first[0][0])
    for size, key in (
        (DAYS, lambda at: at.date()),
        (WEEKS, lambda at: at.isocalendar()[:2]),
        (MONTHS, lambda at: (at.year, at.month)),
    ):
        seen: list[object] = []
        for backup_id, at in newest_first:
            bucket = key(at)
            if bucket in seen:
                continue
            if len(seen) == size:
                break
            seen.append(bucket)
            keep.add(backup_id)
    return keep


async def prune(core: Core, now: datetime | None = None) -> list[str]:
    """The rule of keeping, over every owner; the ids taken off."""
    moment = now or datetime.now(UTC)
    async with core.sessions() as session:
        rows = (
            await session.execute(
                select(Backup.id, Backup.kind, Backup.server_id, Backup.made_at).where(
                    Backup.state == "complete"
                )
            )
        ).all()
    owners: dict[object, list[tuple[str, datetime]]] = {}
    for backup_id, kind, server_id, made_at in rows:
        owners.setdefault(server_id if kind == "server" else "panel", []).append(
            (backup_id, made_at)
        )
    going = [
        backup_id
        for made in owners.values()
        for backup_id, _ in made
        if backup_id not in kept(made, moment)
    ]
    if not going:
        return []
    async with store_of(where_of(core.settings)) as store:
        for backup_id in going:
            async with core.sessions() as session, session.begin():
                found = await session.get(Backup, backup_id, with_for_update=True)
                if found is None or found.state != "complete":
                    continue
                await store.remove_tree(found.place)
                found.state = "pruned"
    return going


async def drop_halves(core: Core, now: datetime | None = None) -> list[str]:
    """Backups left ``receiving`` for longer than a day: gone."""
    moment = now or datetime.now(UTC)
    async with core.sessions() as session:
        halves = (
            await session.execute(
                select(Backup.id, Backup.place).where(
                    Backup.state == "receiving", Backup.created_at < moment - HALF_AFTER
                )
            )
        ).all()
    if not halves:
        return []
    async with store_of(where_of(core.settings)) as store:
        for _, place in halves:
            await store.remove_tree(place)
    async with core.sessions() as session, session.begin():
        for backup_id, _ in halves:
            found = await session.get(Backup, backup_id)
            if found is not None:
                await session.delete(found)
    return [backup_id for backup_id, _ in halves]


def _libpq(url: str) -> str:
    """The Panel's database address as ``pg_dump`` takes it."""
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


async def _dump(url: str) -> AsyncIterator[bytes]:
    """``pg_dump -Fc`` of the Panel's database, as a stream."""
    process = await asyncio.create_subprocess_exec(
        "pg_dump",
        "-Fc",
        "--no-owner",
        "--dbname",
        _libpq(url),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,
    )
    out, err = process.stdout, process.stderr
    if out is None or err is None:  # pipes asked: never so
        raise RuntimeError("pg_dump started without its pipes")
    try:
        while chunk := await out.read(1 << 16):
            yield chunk
        said = await err.read()
        if await process.wait() != 0:
            words = " ".join(said.decode("utf-8", "replace").split())[-300:]
            raise RuntimeError(f"pg_dump: {words}")
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


async def _counted(
    chunks: AsyncIterator[bytes], into: dict[str, object]
) -> AsyncIterator[bytes]:
    hasher, size = hashlib.sha256(), 0
    async for chunk in chunks:
        hasher.update(chunk)
        size += len(chunk)
        yield chunk
    into["bytes"], into["sha256"] = size, hasher.hexdigest()


async def _one(data: bytes) -> AsyncIterator[bytes]:
    yield data


async def panel_copy(core: Core, recipients: Iterable[str]) -> str:
    """The Panel's own database, laid in ``panel/<moment>/``; its id."""
    to = list(recipients)
    made_at = datetime.now(UTC).replace(microsecond=0)
    stamp = made_at.isoformat().replace("+00:00", "Z")
    place = f"panel/{stamp.replace(':', '-')}"
    facts: dict[str, object] = {}
    url = core.settings.database_url.get_secret_value()
    async with store_of(where_of(core.settings)) as store:
        await store.put(
            f"{place}/panel.dump", encrypted(_counted(_dump(url), facts), to)
        )
        manifest = {
            "kind": "panel",
            "made_at": stamp,
            "release": core.settings.release,
            "file": "panel.dump",
            **facts,
        }
        await store.put(
            f"{place}/{MANIFEST}",
            encrypted(_one(json.dumps(manifest, sort_keys=True).encode()), to),
        )
    backup_id = uuid.uuid4().hex
    async with core.sessions() as session, session.begin():
        session.add(
            Backup(
                id=backup_id,
                kind="panel",
                made_at=made_at,
                manifest=manifest,
                place=place,
                state="complete",
                bytes=int(str(facts.get("bytes", 0))),
                done_at=datetime.now(UTC),
            )
        )
    return backup_id


async def panel_copy_due(core: Core, now: datetime | None = None) -> bool:
    moment = now or datetime.now(UTC)
    async with core.sessions() as session:
        newest = await session.scalar(
            select(Backup.made_at)
            .where(Backup.kind == "panel", Backup.state == "complete")
            .order_by(Backup.made_at.desc())
            .limit(1)
        )
    return newest is None or moment - newest >= PANEL_EVERY


async def _manifest_of(store: Store, place: str, identity: Path) -> bytes:
    stream = decrypted(store.get(f"{place}/{MANIFEST}"), identity)
    return b"".join([chunk async for chunk in stream])


async def reread(core: Core) -> list[str]:
    """Backups laid on the backup server by hand: each ``<project>/<server>/
    <moment>/manifest.json`` the account has not, of a server of the Panel,
    whose manifest is of the machine's form -- taken in as complete."""
    taken: list[str] = []
    identity = core.ops.places.age_key
    async with core.sessions() as session:
        known = set(await session.scalars(select(Backup.place)))
        servers = {
            (project.slug, server.name): server
            for server, project in (
                await session.execute(
                    select(Server, Project).join(
                        Project, Project.id == Server.project_id
                    )
                )
            ).all()
        }
    async with store_of(where_of(core.settings)) as store:
        for (slug, name), server in servers.items():
            for path in await store.tree(f"{slug}/{name}"):
                if not path.endswith(f"/{MANIFEST}"):
                    continue
                place = path.removesuffix(f"/{MANIFEST}")
                if place in known:
                    continue
                try:
                    raw = await _manifest_of(store, place, identity)
                    manifest = BackupManifest.model_validate_json(raw)
                except (ValidationError, CryptError, StoreError):
                    continue  # not a backup of the machine's form: not taken
                if manifest.server != name:
                    continue
                files = await store.tree(place)
                data = manifest.model_dump(mode="json", by_alias=True)
                wanted = [
                    (db.file, db.bytes, db.sha256) for db in manifest.databases
                ] + [(v.file, v.bytes, v.sha256) for v in manifest.volumes]
                if any(f"{place}/{file}" not in files for file, _, _ in wanted):
                    continue
                backup_id = uuid.uuid4().hex
                async with core.sessions() as session, session.begin():
                    session.add(
                        Backup(
                            id=backup_id,
                            kind="server",
                            server_id=server.id,
                            project_id=server.project_id,
                            made_at=datetime.fromisoformat(
                                str(data["made_at"]).replace("Z", "+00:00")
                            ),
                            manifest=data,
                            place=place,
                            state="complete",
                            bytes=sum(size for _, size, _ in wanted),
                            done_at=datetime.now(UTC),
                        )
                    )
                    for file, size, sha in wanted:
                        session.add(
                            BackupFile(
                                backup_id=backup_id,
                                file=file,
                                bytes=size,
                                sha256=sha,
                                stored=True,
                            )
                        )
                taken.append(backup_id)
    return taken


async def keeping_round(core: Core) -> None:
    """One round of the backups' work: the halves, the rule of keeping, the
    Panel's copy when a day passed -- nothing when no backup server is set.
    Under the lock of primer-ops: one round in the whole Panel."""
    try:
        where_of(core.settings)
    except StoreUnsetError:
        return
    from app.backups.agent import recipients
    from app.ops.lock import ops_lock

    async with ops_lock(core):
        await drop_halves(core)
        await prune(core)
        if await panel_copy_due(core):
            await panel_copy(core, await recipients(core))
