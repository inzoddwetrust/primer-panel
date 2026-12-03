"""A server's role changed and a server removed from the Panel (DM-252, the
owner's word of 03.12).

**The role.** "Сменить роль" -- the owner's alone (it decides who may deploy):
the passport's ``server.role`` and the server's row change together, one
version up, once the pinned machine's loader passes the passport whole with
the new role (on ``prod`` ``product.ref`` is a release tag -- rule 4 -- and so
on); a refused one says the rules. The history stays as it was; the rights of
a deploy and the buttons go by the new role from now on; the box takes it on
"apply".

**The removal.** "Удалить сервер": only from the Panel -- the server and all
its history go at once (commands, runs, their events and verdicts, its state,
tokens, its passport and secrets in the base, accesses and invites to it
alone), its name free again; the audit stays (it is only added to), and the
copy in GitHub stays its history. Or first ``destroy --all`` on the server:
the command is queued and remembered (``servers.removal_command``); its green
verified verdict removes the server (``removed_by_verdict``); a red one leaves
it, said on its card. The box's agent outlives both: it knocks on, and the
Panel answers it ``box-unknown`` (the machine's ``TRANSPORT``, repeated with no
end -- read at primer@b1236ef); the window says so until the machine can take
itself off a server.
"""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.permissions import Permission
from app.access.rules import ServerScope, ServerWrite
from app.agent.people import CommandIn, CommandOut, enqueue
from app.agent.verbs import needed_permission
from app.audit.models import ActorKind
from app.audit.service import record
from app.core.errors import ErrorClass, PanelError
from app.core.state import Core, get_core
from app.ops.passport import checked
from app.passports.store import joined, put, stored, text_of, values_of
from app.passports.work import secrets_key

router = APIRouter(prefix="/api/v1/servers/{server_id}")
OnServer = Annotated[ServerScope, Depends(ServerWrite())]
CoreOf = Annotated[Core, Depends(get_core)]

ROLES = ("test", "prod")


class RoleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["test", "prod"]
    # the passport's version the change is asked on
    base: int = Field(ge=1)


class RemoveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # "panel" -- only from the Panel; "destroy" -- destroy --all first
    how: Literal["panel", "destroy"]
    confirmed: bool = False


class Removed(BaseModel):
    removed: bool
    # the destroy --all queued, when it comes first
    command: CommandOut | None = None


@router.post("/role")
async def change_role(body: RoleIn, found: OnServer, core: CoreOf) -> dict[str, object]:
    """The server's role, the owner's alone; its passport with it."""
    if not found.scope.actor.is_superadmin:
        raise PanelError(ErrorClass.FORBIDDEN, "the role is the owner's to change")
    server, session = found.server, found.scope.session
    was = server.role
    if was == body.role:
        raise PanelError(ErrorClass.INVALID, f"the server is {was} already")
    if was not in ROLES:
        raise PanelError(ErrorClass.INVALID, f"a server of role {was} keeps it")
    now = await stored(session, server.id, lock=True)
    if now is None:
        raise PanelError(
            ErrorClass.NOT_FOUND, "the server has no passport in the Panel"
        )
    if now.row.version != body.base:
        raise PanelError(
            ErrorClass.CONFLICT,
            f"the passport has changed since {body.base}: read it again",
        )
    key = await secrets_key(core)
    whole = joined(now.row.text, await values_of(session, key, server.id))
    part = whole.get("server")
    whole["server"] = {**(part if isinstance(part, dict) else {}), "role": body.role}
    whole["version"] = body.base + 1
    after = checked(text_of(whole).encode())
    if after.problems:
        raise PanelError(
            ErrorClass.INVALID,
            f"the passport is refused as {body.role}: {'; '.join(after.problems)}",
        )
    row = await put(
        session, key, server.id, whole, actor=found.scope.actor.user_id, base=body.base
    )
    server.role = body.role
    record(
        session,
        actor_kind=ActorKind.USER,
        actor_id=found.scope.actor.user_id,
        project_id=found.scope.project.id,
        action="server.role",
        object_kind="server",
        object_id=str(server.id),
        details={"from": was, "to": body.role, "version": row.version},
    )
    core.wake.set()
    return {"role": body.role, "version": row.version}


# The history of a server, leaves first -- by the foreign keys of the schema
# (read from it at DM-241 FIX: events, verdicts -> runs -> commands; every
# table -> servers); the passport's tables go by their CASCADE.
_GOES = (
    "DELETE FROM events WHERE run_id IN (SELECT run_id FROM runs WHERE server_id = :s)",
    "DELETE FROM verdicts WHERE server_id = :s",
    "DELETE FROM runs WHERE server_id = :s",
    "DELETE FROM commands WHERE server_id = :s",
    "DELETE FROM server_states WHERE server_id = :s",
    "DELETE FROM registration_tokens WHERE server_id = :s",
    # an access to this server alone goes with it -- kept, it would read as an
    # access to the whole project
    "DELETE FROM memberships WHERE server_id = :s",
    "DELETE FROM invites WHERE server_id = :s",
    "DELETE FROM servers WHERE id = :s",
)


async def remove(session: AsyncSession, server_id: uuid.UUID) -> None:
    """The server and its history, gone (the caller records why)."""
    for statement in _GOES:
        await session.execute(text(statement), {"s": server_id})


async def removed_by_verdict(
    session: AsyncSession,
    server_id: uuid.UUID,
    command_id: uuid.UUID | None,
    green: bool,
) -> bool:
    """A green verified verdict of the destroy --all the removal waits for:
    the server goes (DM-252, P4). Whether it went."""
    if not green or command_id is None:
        return False
    waits = await session.scalar(
        text("SELECT removal_command FROM servers WHERE id = :s FOR UPDATE"),
        {"s": server_id},
    )
    if waits != command_id:
        return False
    project = await session.scalar(
        text("SELECT project_id FROM servers WHERE id = :s"), {"s": server_id}
    )
    record(
        session,
        actor_kind=ActorKind.SYSTEM,
        actor_id=None,
        project_id=project,
        action="server.remove",
        object_kind="server",
        object_id=str(server_id),
        details={"how": "destroy", "command": str(command_id)},
    )
    await remove(session, server_id)
    return True


@router.delete("")
async def remove_server(body: RemoveIn, found: OnServer) -> Removed:
    """Only from the Panel, or destroy --all first (then the Panel removes
    it by the green verdict)."""
    scope, server = found.scope, found.server
    if not scope.actor.is_superadmin and Permission.SERVERS not in scope.permissions:
        raise PanelError(ErrorClass.FORBIDDEN, "The permission servers is needed")
    if not body.confirmed:
        raise PanelError(ErrorClass.CONFLICT, "a removal is confirmed first")
    if body.how == "panel":
        record(
            scope.session,
            actor_kind=ActorKind.USER,
            actor_id=scope.actor.user_id,
            project_id=scope.project.id,
            action="server.remove",
            object_kind="server",
            object_id=str(server.id),
            details={"how": "panel", "name": server.name},
        )
        await remove(scope.session, server.id)
        return Removed(removed=True)
    command = await enqueue(
        found,
        CommandIn(
            verb="destroy", args={"all": True, "confirm": server.name}, confirmed=True
        ),
        needed_permission,
    )
    server.removal_command = command.id
    return Removed(removed=False, command=CommandOut.model_validate(command))
