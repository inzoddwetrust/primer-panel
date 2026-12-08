"""The backups on the Panel's screens (DM-228).

    GET  /api/v1/servers/{id}/backups   any member: the server's backups, and
                                        those of the project's other servers (a move)
    GET  /api/v1/projects/{id}/backups  any member: the project's, for a new server's
                                        install with a restore
    GET  /api/v1/panel/backups          the superadmin: the Panel's own copies
    POST /api/v1/panel/backups          the superadmin: a copy of the Panel now
    POST /api/v1/backups/reread         the superadmin: take in backups laid by hand

Taking a server's backup and putting one back are commands of the queue
(``backup``, ``restore panel:<id>``, ``install --restore panel:<id>``) -- their
permissions and confirmations are the queue's.
"""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select

from app.access.actor import Actor
from app.access.rules import ProjectRead, Scope, ServerRead, ServerScope, Superadmin
from app.backups.agent import recipients, unset
from app.backups.crypt import CryptError
from app.backups.keeping import panel_copy, reread
from app.backups.models import Backup
from app.backups.sftp import StoreError, StoreUnsetError, where_of
from app.core.errors import ErrorClass, PanelError
from app.core.state import Core, get_core
from app.ops.lock import ops_lock
from app.projects.models import Server

router = APIRouter(prefix="/api/v1")
Reading = Annotated[ServerScope, Depends(ServerRead())]
ProjectReading = Annotated[Scope, Depends(ProjectRead())]
Owner = Annotated[Actor, Depends(Superadmin())]
CoreOf = Annotated[Core, Depends(get_core)]


class BackupRow(BaseModel):
    id: str
    made_at: datetime
    bytes: int
    databases: int
    volumes: int
    server: str | None  # whose -- for a move, another of the project
    place: str


class ServerBackups(BaseModel):
    # the backup server is set in the Panel's passport; not -- the manual way
    store: bool
    own: list[BackupRow]
    others: list[BackupRow]


def _row(backup: Backup, server: str | None) -> BackupRow:
    manifest = backup.manifest
    databases = manifest.get("databases")
    volumes = manifest.get("volumes")
    return BackupRow(
        id=backup.id,
        made_at=backup.made_at,
        bytes=backup.bytes,
        databases=len(databases) if isinstance(databases, list) else 0,
        volumes=len(volumes) if isinstance(volumes, list) else 0,
        server=server,
        place=backup.place,
    )


def _set(core: Core) -> bool:
    try:
        where_of(core.settings)
    except StoreUnsetError:
        return False
    return True


@router.get("/servers/{server_id}/backups")
async def server_backups(found: Reading, core: CoreOf) -> ServerBackups:
    rows = await found.scope.session.execute(
        select(Backup, Server.name)
        .join(Server, Server.id == Backup.server_id)
        .where(
            Backup.project_id == found.server.project_id,
            Backup.kind == "server",
            Backup.state == "complete",
        )
        .order_by(Backup.made_at.desc())
    )
    own: list[BackupRow] = []
    others: list[BackupRow] = []
    for backup, name in rows.all():
        (own if backup.server_id == found.server.id else others).append(
            _row(backup, name)
        )
    return ServerBackups(store=_set(core), own=own, others=others)


@router.get("/projects/{project_id}/backups")
async def project_backups(scope: ProjectReading, core: CoreOf) -> ServerBackups:
    rows = await scope.session.execute(
        select(Backup, Server.name)
        .join(Server, Server.id == Backup.server_id)
        .where(
            Backup.project_id == scope.project.id,
            Backup.kind == "server",
            Backup.state == "complete",
        )
        .order_by(Backup.made_at.desc())
    )
    others = [_row(backup, name) for backup, name in rows.all()]
    return ServerBackups(store=_set(core), own=[], others=others)


@router.get("/panel/backups")
async def panel_backups(actor: Owner, core: CoreOf) -> ServerBackups:
    async with core.sessions() as session:
        found = await session.scalars(
            select(Backup)
            .where(Backup.kind == "panel", Backup.state == "complete")
            .order_by(Backup.made_at.desc())
        )
        own = [_row(backup, None) for backup in found]
    return ServerBackups(store=_set(core), own=own, others=[])


def _refused(error: Exception) -> PanelError:
    return PanelError(
        ErrorClass.UNAVAILABLE, f"the backup server took nothing: {error}"
    )


@router.post("/panel/backups", status_code=201)
async def take_panel_copy(actor: Owner, core: CoreOf) -> dict[str, str]:
    if not _set(core):
        raise unset()
    try:
        async with ops_lock(core):
            made = await panel_copy(core, await recipients(core))
    except (StoreError, CryptError, RuntimeError) as error:
        raise _refused(error) from error
    return {"id": made}


@router.post("/backups/reread")
async def reread_store(actor: Owner, core: CoreOf) -> dict[str, int]:
    if not _set(core):
        raise unset()
    try:
        async with ops_lock(core):
            taken = await reread(core)
    except (StoreError, CryptError) as error:
        raise _refused(error) from error
    return {"taken": len(taken)}
