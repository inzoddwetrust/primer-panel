"""A box's backup through the Panel (DM-228; the machine's protocol of
v0.1.19: ``pridem/agent/client.py``, ``pridem/steps/backups.py``).

    POST /agent/v1/backups                          offer: BackupOffer -> BackupAccepted
    PUT  /agent/v1/backups/{id}/files/{file}        a file, a stream signed by sha256
    POST /agent/v1/backups/{id}/done                every file sent
    GET  /agent/v1/backups/{id}/manifest            a restore: the backup's manifest
    GET  /agent/v1/backups/{id}/files/{file}        a restore: a file, a stream

**The offer** is the box's own server's: its manifest names the server. A
second offer of the same run is the same backup -- ``have`` names the files
the backup server holds whole already, which the box does not send again.

**A file** passes through: its bytes counted and hashed as they come (never
more than the manifest's size; its sha256 the manifest's), encrypted once by
``age`` for the Panel and the owner, laid on the backup server through
``.part`` -- nothing of it on the Panel's disk. A file that breaks a rule, or
a cut, leaves nothing and is not marked.

**Done**: every file laid -- the manifest, encrypted too, beside them; the
backup is complete and shown. Not every file -- 409, it stays unseen.

**A restore** reads a complete backup of the box's own project -- its own
server's, or another's (a move); another project's is not found. The file is
decrypted as it comes and given never longer than its manifest says.
"""

import hashlib
import json
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pridem.protocol import CONTENT_SHA256_HEADER, BackupAccepted, BackupOffer
from pydantic import ValidationError
from sqlalchemy import select

from app.agent.box import BoxRequest, BoxSigned
from app.agent.tolerant import read_known
from app.backups.crypt import CryptError, decrypted, encrypted
from app.backups.models import Backup, BackupFile
from app.backups.sftp import StoreError, StoreUnsetError, store_of, where_of
from app.core.errors import ErrorClass, PanelError
from app.core.state import Core, get_core
from app.ops.passport import age_public_key
from app.projects.models import Project

router = APIRouter(prefix="/agent/v1")
Box = Annotated[BoxRequest, Depends(BoxSigned())]
BoxStream = Annotated[BoxRequest, Depends(BoxSigned(stream=True))]
CoreOf = Annotated[Core, Depends(get_core)]

MANIFEST = "manifest.json"
NOT_OF_THE_PROTOCOL = "the offer is not of the protocol"


class FileRefusedError(Exception):
    """A file's bytes break its manifest: longer, or of another sha256."""


def unset() -> PanelError:
    return PanelError(
        ErrorClass.UNAVAILABLE, "the backup server is not set in the Panel's passport"
    )


def _moment(value: str) -> str:
    """The manifest's moment as a directory: no ':' (a name of every FS)."""
    return value.replace(":", "-")


async def recipients(core: Core) -> list[str]:
    """The Panel's public age key and the owner's: a backup opens with either."""
    panel = age_public_key(core.ops.places.age_key.read_text())
    return [panel, core.settings.ops_owner_age]


def _files_of(manifest: dict[str, object]) -> list[tuple[str, int, str]]:
    found: list[tuple[str, int, str]] = []
    for part in ("databases", "volumes"):
        items = manifest.get(part)
        for item in items if isinstance(items, list) else []:
            if isinstance(item, dict):
                found.append(
                    (str(item["file"]), int(item["bytes"]), str(item["sha256"]))
                )
    return found


@router.post("/backups")
async def offer(box: Box, core: CoreOf) -> JSONResponse:
    """A backup the box made: the Panel's id of it, and the files it holds."""
    try:
        taken = read_known(BackupOffer, box.body)  # DM-293: newer fields passed over
    except ValidationError as error:
        raise PanelError(
            ErrorClass.INVALID, "the offer is not of the protocol"
        ) from error
    server, session = box.server, box.session
    manifest = taken.manifest.model_dump(mode="json", by_alias=True)
    if taken.manifest.server != server.name:
        raise PanelError(ErrorClass.INVALID, "the manifest names another server")
    try:
        where_of(core.settings)
    except StoreUnsetError as error:
        raise unset() from error
    found = await session.scalar(
        select(Backup).where(
            Backup.server_id == server.id,
            Backup.run_id == taken.run_id,
            Backup.state != "pruned",
        )
    )
    if found is None:
        project = await session.get(Project, server.project_id)
        if project is None:
            raise PanelError(ErrorClass.NOT_FOUND, "the server's project is gone")
        made_at = str(manifest["made_at"])  # as the box wrote it, "...Z"
        found = Backup(
            id=uuid.uuid4().hex,
            kind="server",
            server_id=server.id,
            project_id=server.project_id,
            run_id=taken.run_id,
            made_at=datetime.fromisoformat(made_at.replace("Z", "+00:00")),
            manifest=manifest,
            place=f"{project.slug}/{server.name}/{_moment(made_at)}",
            state="receiving",
            bytes=sum(size for _, size, _ in _files_of(manifest)),
        )
        session.add(found)
        for file, size, sha in _files_of(manifest):
            session.add(
                BackupFile(backup_id=found.id, file=file, bytes=size, sha256=sha)
            )
        await session.flush()
        status = 201
    else:
        status = 200
    have = await session.scalars(
        select(BackupFile.file).where(
            BackupFile.backup_id == found.id, BackupFile.stored.is_(True)
        )
    )
    accepted = BackupAccepted(backup_id=found.id, have=sorted(have))
    return JSONResponse(accepted.model_dump(mode="json"), status_code=status)


async def _receiving(box: BoxRequest, backup_id: str) -> Backup:
    found = await box.session.get(Backup, backup_id)
    if found is None or found.server_id != box.server.id:
        raise PanelError(ErrorClass.NOT_FOUND, "no such backup of this server")
    if found.state != "receiving":
        raise PanelError(ErrorClass.CONFLICT, f"the backup is {found.state}")
    return found


async def _checked(
    stream: AsyncIterator[bytes], size: int, sha256: str
) -> AsyncIterator[bytes]:
    """The body as it comes: never longer than ``size``, its sha256 the
    manifest's -- a breach raised inside the stream, so nothing is laid."""
    hasher, seen = hashlib.sha256(), 0
    async for chunk in stream:
        seen += len(chunk)
        if seen > size:
            raise FileRefusedError(f"longer than its manifest's {size} bytes")
        hasher.update(chunk)
        yield chunk
    if seen != size or hasher.hexdigest() != sha256:
        raise FileRefusedError("its size or sha256 is not its manifest's")


@router.put("/backups/{backup_id}/files/{file:path}", status_code=204)
async def put_file(
    backup_id: str, file: str, request: Request, box: BoxStream, core: CoreOf
) -> Response:
    found = await _receiving(box, backup_id)
    row = await box.session.get(BackupFile, (backup_id, file))
    if row is None:
        raise PanelError(ErrorClass.NOT_FOUND, "no such file in the backup's manifest")
    if request.headers.get(CONTENT_SHA256_HEADER) != row.sha256:
        raise PanelError(ErrorClass.INVALID, "the file's sha256 is not its manifest's")
    place, size, sha = f"{found.place}/{file}", row.bytes, row.sha256
    await box.session.commit()  # no row held while the file streams
    try:
        to = await recipients(core)
        async with store_of(where_of(core.settings)) as store:
            await store.put(place, encrypted(_checked(request.stream(), size, sha), to))
    except StoreUnsetError as error:
        raise unset() from error
    except FileRefusedError as error:
        raise PanelError(ErrorClass.INVALID, str(error)) from error
    except (StoreError, CryptError) as error:
        raise PanelError(
            ErrorClass.UNAVAILABLE, f"the backup server took no file: {error}"
        ) from error
    async with core.sessions() as session, session.begin():
        stored = await session.get(BackupFile, (backup_id, file), with_for_update=True)
        if stored is not None:
            stored.stored = True
    return Response(status_code=204)


async def _bytes(data: bytes) -> AsyncIterator[bytes]:
    yield data


@router.post("/backups/{backup_id}/done", status_code=204)
async def done(backup_id: str, box: Box, core: CoreOf) -> Response:
    found = await _receiving(box, backup_id)
    missing = await box.session.scalars(
        select(BackupFile.file).where(
            BackupFile.backup_id == backup_id, BackupFile.stored.is_(False)
        )
    )
    left = sorted(missing)
    if left:
        raise PanelError(ErrorClass.CONFLICT, f"files not sent: {', '.join(left)}")
    manifest = json.dumps(found.manifest, sort_keys=True).encode()
    place = f"{found.place}/{MANIFEST}"
    try:
        to = await recipients(core)
        async with store_of(where_of(core.settings)) as store:
            await store.put(place, encrypted(_bytes(manifest), to))
    except StoreUnsetError as error:
        raise unset() from error
    except (StoreError, CryptError) as error:
        raise PanelError(
            ErrorClass.UNAVAILABLE, f"the backup server took no manifest: {error}"
        ) from error
    found.state = "complete"
    found.done_at = datetime.now(UTC)
    return Response(status_code=204)


async def _restorable(box: BoxRequest, backup_id: str) -> Backup:
    """A complete backup of the box's own project; another's is not found."""
    found = await box.session.get(Backup, backup_id.removeprefix("panel:"))
    if (
        found is None
        or found.state != "complete"
        or found.kind != "server"
        or found.project_id != box.server.project_id
    ):
        raise PanelError(ErrorClass.NOT_FOUND, "no such backup for this server")
    return found


@router.get("/backups/{backup_id}/manifest")
async def get_manifest(backup_id: str, box: Box) -> JSONResponse:
    found = await _restorable(box, backup_id)
    return JSONResponse(found.manifest)


@router.get("/backups/{backup_id}/files/{file:path}")
async def get_file(
    backup_id: str, file: str, box: Box, core: CoreOf
) -> StreamingResponse:
    found = await _restorable(box, backup_id)
    row = await box.session.get(BackupFile, (found.id, file))
    if row is None or PurePosixPath(file).name == MANIFEST:
        raise PanelError(ErrorClass.NOT_FOUND, "no such file in the backup")
    place, size = f"{found.place}/{file}", row.bytes
    await box.session.commit()
    try:
        where = where_of(core.settings)
    except StoreUnsetError as error:
        raise unset() from error
    identity = core.ops.places.age_key

    async def body() -> AsyncIterator[bytes]:
        given = 0
        async with store_of(where) as store:
            async for chunk in decrypted(store.get(place), identity):
                room = size - given
                if room <= 0:
                    return
                part = chunk[:room]
                given += len(part)
                yield part

    return StreamingResponse(body(), media_type="application/octet-stream")
