"""\"Refresh from the store\" (DM-246, P4 of the gate): the passport primer-ops
holds, by the person's button -- read (git and sops here, by the person's
action, not by a request of the screen), compared with the Panel's, and, on
the person's word, put in the Panel's base one version up.

The difference says the fields' values -- they are no secrets -- and of a
secret only that it changed, came or went: never a value."""

import uuid
from collections.abc import Mapping
from contextlib import suppress
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.actions import Action
from app.access.actor import Actor
from app.access.models import Membership
from app.access.rules import AnyActor, ServerScope, _server_scope
from app.audit.models import ActorKind
from app.audit.service import record
from app.core.database import get_db_reader
from app.core.errors import ErrorClass, PanelError
from app.core.state import Core, get_core
from app.ops.lock import ops_lock
from app.ops.passport import (
    DamagedError,
    NotRecipientError,
    checked,
    decrypted,
    passport_path,
)
from app.ops.repo import NotAFileError
from app.ops.router import Reading, Writing, _needs_passport, _unreachable
from app.ops.run import OpsCommandError
from app.passports.models import PassportMove
from app.passports.store import (
    _leaves,
    joined,
    put,
    secret_paths,
    stored,
    text_of,
    values_of,
)
from app.passports.work import secrets_key
from app.projects.models import Server

router = APIRouter(prefix="/api/v1/servers/{server_id}/passport/store")
NO_PASSPORT_THERE = "the passport in primer-ops is no passport"
CoreOf = Annotated[Core, Depends(get_core)]


class FieldChange(BaseModel):
    path: str
    panel: object
    store: object


class SecretChange(BaseModel):
    path: str
    change: Literal["changed", "added", "removed"]


class Difference(BaseModel):
    """The store's passport against the Panel's: ``base`` -- the Panel's
    version it is compared with (none -- the Panel has none)."""

    base: int | None
    store_version: int | None
    fields: list[FieldChange]
    secrets: list[SecretChange]
    same: bool


class TakeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base: int | None = Field(default=None, ge=1)


class TakeOne(TakeIn):
    id: uuid.UUID


async def _store_passport(core: Core, name: str) -> dict[str, object]:
    """The passport of primer-ops' head, decrypted in memory."""
    repo = core.ops
    try:
        async with ops_lock(core):
            head = await repo.head()
            found = None if head is None else await repo.file(head, passport_path(name))
            if found is None:
                raise PanelError(
                    ErrorClass.NOT_FOUND, f"no {passport_path(name)} in primer-ops"
                )
            plain = checked(await decrypted(repo.places, found.content))
    except (OpsCommandError, OSError) as error:
        raise _unreachable(error) from error
    except (NotRecipientError, DamagedError, NotAFileError) as error:
        raise PanelError(
            ErrorClass.CONFLICT, f"the passport in primer-ops does not read: {error}"
        ) from error
    if not plain.data:
        raise PanelError(
            ErrorClass.CONFLICT, "the passport in primer-ops is no passport"
        )
    return plain.data


def _plain_fields(data: Mapping[str, object]) -> dict[str, object]:
    secrets = set(secret_paths(data))
    return {
        ".".join(path): value
        for path, value in _leaves(dict(data), ())
        if ".".join(path) not in secrets and path != ("version",)
    }


def _change(
    path: str, a: Mapping[str, object], b: Mapping[str, object]
) -> Literal["changed", "added", "removed"]:
    if path not in a:
        return "added"
    return "removed" if path not in b else "changed"


def difference(
    panel: Mapping[str, object] | None, store: Mapping[str, object]
) -> tuple[list[FieldChange], list[SecretChange]]:
    """Fields by value, secrets by change only."""
    mine = _plain_fields(panel or {})
    theirs = _plain_fields(store)
    fields = [
        FieldChange(path=path, panel=mine.get(path), store=theirs.get(path))
        for path in sorted(set(mine) | set(theirs))
        if mine.get(path) != theirs.get(path)
    ]
    a, b = secret_paths(panel or {}), secret_paths(store)
    secrets = [
        SecretChange(
            path=path,
            change="added"
            if path not in a
            else "removed"
            if path not in b
            else "changed",
        )
        for path in sorted(set(a) | set(b))
        if a.get(path) != b.get(path)
    ]
    return fields, secrets


async def _panel_whole(
    session: AsyncSession, core: Core, server: uuid.UUID
) -> tuple[int | None, dict[str, object] | None]:
    now = await stored(session, server)
    if now is None:
        return None, None
    values = await values_of(session, await secrets_key(core), server)
    return now.row.version, joined(now.row.text, values)


@router.get("")
async def compare(found: Reading, core: CoreOf) -> Difference:
    """The difference of the store's passport and the Panel's; nothing kept."""
    _needs_passport(found, Action.PASSPORT_EDIT)
    base, mine = await _panel_whole(found.scope.session, core, found.server.id)
    name = found.server.name
    await found.scope.session.commit()  # no lock of the project over primer-ops
    theirs = await _store_passport(core, name)
    fields, secrets = difference(mine, theirs)
    version = theirs.get("version")
    return Difference(
        base=base,
        store_version=version if isinstance(version, int) else None,
        fields=fields,
        secrets=secrets,
        same=not fields and not secrets,
    )


@router.post("")
async def take(body: TakeIn, found: Writing, core: CoreOf) -> dict[str, int]:
    """The store's passport put in the Panel's base, one version up from the
    one it was compared with (``base``; none -- the Panel had none)."""
    _needs_passport(found, Action.PASSPORT_EDIT)
    name, server = found.server.name, found.server.id
    actor = found.scope.actor.user_id
    await found.scope.session.commit()
    version = await _take(core, server, name, body.base, actor)
    core.wake.set()
    return {"version": version}


async def _take(
    core: Core, server: uuid.UUID, name: str, base: int | None, actor: uuid.UUID
) -> int:
    """The store's passport of ``server`` put in the base on ``base``."""
    theirs = await _store_passport(core, name)
    async with core.sessions() as session, session.begin():
        project = await session.scalar(
            select(Server.project_id).where(Server.id == server)
        )
        now = await stored(session, server, lock=True)
        if (now.row.version if now else None) != base:
            raise PanelError(
                ErrorClass.CONFLICT, "the passport changed meanwhile: compare again"
            )
        whole = dict(theirs)
        if now is not None:
            whole["version"] = now.row.version + 1
        after = checked(text_of(whole).encode())
        if after.problems:
            raise PanelError(
                ErrorClass.INVALID,
                f"the passport of primer-ops is refused: {'; '.join(after.problems)}",
            )
        row = await put(
            session, await secrets_key(core), server, whole, actor=actor, base=base
        )
        moved = await session.get(PassportMove, server)
        if moved is not None:
            await session.delete(moved)
        record(
            session,
            actor_kind=ActorKind.USER,
            actor_id=actor,
            project_id=project,
            action="passport.from_store",
            object_kind="server",
            object_id=str(server),
            details={"version": row.version},
        )
        return row.version


# --- every server: "Серверы" -> "Обновить из GitHub <name>" -------------------

fleet_router = APIRouter(prefix="/api/v1/passports/store")


class ServerDifference(BaseModel):
    id: uuid.UUID
    name: str
    base: int | None
    changes: int | None  # None -- primer-ops' file did not read
    same: bool
    said: str | None


class EveryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    servers: list[TakeOne] = Field(min_length=1, max_length=200)


async def _mine(session: AsyncSession, actor: Actor) -> list[ServerScope]:
    """The servers whose passport the person may edit."""
    query = select(Server.id).where(Server.detached_at.is_(None))
    if not actor.is_superadmin:
        seen = select(Membership.project_id).where(
            Membership.user_id == actor.user_id, Membership.revoked_at.is_(None)
        )
        query = query.where(Server.project_id.in_(seen))
    found: list[ServerScope] = []
    for server_id in (await session.scalars(query.order_by(Server.name))).all():
        with suppress(PanelError):
            scope = await _server_scope(session, actor, server_id, lock=False)
            _needs_passport(scope, Action.PASSPORT_EDIT)
            found.append(scope)
    return found


@fleet_router.get("")
async def compare_every(
    actor: Annotated[Actor, Depends(AnyActor())],
    session: Annotated[AsyncSession, Depends(get_db_reader)],
    core: CoreOf,
) -> list[ServerDifference]:
    """Each server the person may edit the passport of, against primer-ops:
    how many changes -- the changes themselves are the server's own window."""
    mine = [(s.server.id, s.server.name) for s in await _mine(session, actor)]
    wholes = {sid: await _panel_whole(session, core, sid) for sid, _ in mine}
    await session.commit()
    found: list[ServerDifference] = []
    for server_id, name in mine:
        base, panel = wholes[server_id]
        try:
            theirs = await _store_passport(core, name)
        except PanelError as error:
            found.append(
                ServerDifference(
                    id=server_id,
                    name=name,
                    base=base,
                    changes=None,
                    same=False,
                    said=error.message,
                )
            )
            continue
        fields, secrets = difference(panel, theirs)
        changes = len(fields) + len(secrets)
        found.append(
            ServerDifference(
                id=server_id,
                name=name,
                base=base,
                changes=changes,
                same=changes == 0,
                said=None,
            )
        )
    return found


@fleet_router.post("")
async def take_every(
    body: EveryIn,
    actor: Annotated[Actor, Depends(AnyActor())],
    session: Annotated[AsyncSession, Depends(get_db_reader)],
    core: CoreOf,
) -> list[dict[str, object]]:
    """The store's passport of each server marked, each on the version it
    was compared with; a server the person may not edit -- not found."""
    allowed = {s.server.id: s.server.name for s in await _mine(session, actor)}
    await session.commit()
    done: list[dict[str, object]] = []
    for one in body.servers:
        name = allowed.get(one.id)
        if name is None:
            raise PanelError(ErrorClass.NOT_FOUND, f"server {one.id}: not found")
        version = await _take(core, one.id, name, one.base, actor.user_id)
        done.append({"id": str(one.id), "version": version})
    core.wake.set()
    return done
