"""What people do about servers in the API (DM-153): a registration token, a
command in a server's queue, the server's commands.

- **A registration token** -- one-time, an hour (``PRIMER-PANEL-TZ-2`` 4),
  the permission ``servers``; shown once, kept as its sha256. Changed by
  DM-157: shown with the release of the Panel's machine and its
  ``install.sh``; its state -- used, by which server, or not -- is read back
  without it, for the screen of a new server.
- **A command** is a verb of the machine the Panel runs (``pridem.verbs.VERBS``
  of the pinned release) for one server, checked before the queue:
  the verb is in the registry; its arguments pass the verb's own model; the
  verb with them is a button (``app.agent.verbs.not_a_button``, DM-202: what
  is not a button is not queued -- ``invalid``, before the permission, so it
  does not tell which permission a button would need); the person holds the
  action's permission (``app.access.actions``: by the verb and the server's
  role); a destructive command (``app.agent.verbs``) comes confirmed and its
  ``confirm`` is the server's name (the machine's ``--confirm``; changed by
  DM-229: the person ticks "I understand" and the Panel puts the name -- R-18
  cancelled by the owner); on ``prod`` every
  action but reading comes confirmed. Then it is ``queued``, with an audit
  row. Changed by DM-155: the rules of verbs moved to ``app.agent.verbs``.
  Changed by DM-218: ``self-update`` -- refused for a box whose machine has
  no such verb or is not known; a rollback of the machine comes confirmed.
- **What a server's card reads** (DM-155): its runs, the last first, and the
  buttons the person has on it (``app.agent.verbs.buttons``).
- **A server of a project the person does not see is "not found"**, as every
  object of the Panel (DM-149).
"""

import hashlib
import secrets
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated

import pridem
from fastapi import APIRouter, Depends
from pridem.verbs import VERBS
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.permissions import Permission
from app.access.rules import (
    ProjectRead,
    ProjectWrite,
    Scope,
    ServerRead,
    ServerScope,
    ServerWrite,
)
from app.agent.kept import Copy, Releases, copies, releases
from app.agent.models import (
    Command,
    CommandState,
    RegistrationToken,
    Run,
    ServerState,
    Verdict,
)
from app.agent.queue import expire_taken
from app.agent.verbs import (
    CONFIRM,
    buttons,
    destructive,
    needed_permission,
    needs_sure,
    no_self_update,
    not_a_button,
    rolls_back,
)
from app.audit.models import ActorKind
from app.audit.service import record
from app.core.errors import ErrorClass, PanelError
from app.core.state import Core, get_core
from app.projects.models import Server
from app.runs.findings import Findings, findings_of
from app.runs.who import SELF_UPDATE, StartedBy, started_by

router = APIRouter(prefix="/api/v1")

TOKEN_TTL = timedelta(hours=1)

ServersWrites = Annotated[Scope, Depends(ProjectWrite(Permission.SERVERS))]
ServersReads = Annotated[Scope, Depends(ProjectRead(Permission.SERVERS))]
OnServer = Annotated[ServerScope, Depends(ServerWrite())]
AboutServer = Annotated[ServerScope, Depends(ServerRead())]


RELEASES = "https://github.com/inzoddwetrust/primer/releases/download"
"""Where the machine's releases are: ``install.sh`` of a release is an asset."""

BOX_REFUSALS = (
    "token-unknown",
    "token-used",
    "token-expired",
    "name-taken",
    "product-mismatch",
    "protocol-too-old",
    "protocol-too-new",
    "register:already",
)
"""What a box may hear from ``pridem register`` (contract 4's refusals of a
registration and the machine's own ``register:already``): the screen says
what each means (DM-157)."""


class TokenCreated(BaseModel):
    """A registration token, shown once, with what the screen of a new server
    needs (changed by DM-157): the release of the Panel's machine, its
    ``install.sh`` and the codes a box may hear."""

    id: uuid.UUID
    token: str
    expires_at: datetime
    release: str
    install_url: str
    box_refusals: list[str]


class TokenState(BaseModel):
    """A registration token as the screen polls it -- never the token."""

    id: uuid.UUID
    expires_at: datetime
    used_at: datetime | None
    server: dict[str, object] | None


class CommandIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verb: str = Field(min_length=1, max_length=64)
    args: dict[str, object] = {}
    confirmed: bool = False


class CommandOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    server_id: uuid.UUID
    verb: str
    args: dict[str, object]
    state: str
    requested_by: uuid.UUID
    requested_at: datetime
    confirmed_at: datetime | None
    taken_at: datetime | None
    refusal: str | None
    # DM-229: the run the box made of it, once it began
    run_id: str | None


@router.post("/projects/{project_id}/registration-tokens", status_code=201)
async def create_registration_token(scope: ServersWrites) -> TokenCreated:
    token = secrets.token_urlsafe(32)
    row = RegistrationToken(
        token_hash=hashlib.sha256(token.encode()).hexdigest(),
        project_id=scope.project.id,
        created_by=scope.actor.user_id,
        expires_at=datetime.now(UTC) + TOKEN_TTL,
    )
    scope.session.add(row)
    await scope.session.flush()
    record(
        scope.session,
        actor_kind=ActorKind.USER,
        actor_id=scope.actor.user_id,
        project_id=scope.project.id,
        action="registration_token.create",
        object_kind="registration_token",
        object_id=str(row.id),
        details={"expires_at": row.expires_at.isoformat()},
    )
    return TokenCreated(
        id=row.id,
        token=token,
        expires_at=row.expires_at,
        release=pridem.__version__,
        install_url=f"{RELEASES}/v{pridem.__version__}/install.sh",
        box_refusals=list(BOX_REFUSALS),
    )


@router.get("/projects/{project_id}/registration-tokens/{token_id}")
async def registration_token(token_id: uuid.UUID, scope: ServersReads) -> TokenState:
    """Whether a token of the project is used, and by which server (DM-157)."""
    row = await scope.session.scalar(
        select(RegistrationToken).where(
            RegistrationToken.id == token_id,
            RegistrationToken.project_id == scope.project.id,
        )
    )
    if row is None:
        raise PanelError(ErrorClass.NOT_FOUND, "Not found")
    server = None
    if row.server_id is not None:
        found = await scope.session.get(Server, row.server_id)
        if found is not None:
            server = {"id": str(found.id), "name": found.name}
    return TokenState(
        id=row.id, expires_at=row.expires_at, used_at=row.used_at, server=server
    )


Needed = Callable[[str, dict[str, object], str], Permission | None]
"""The permission a command needs, by its verb, arguments and server's role."""


@router.post("/servers/{server_id}/commands", status_code=201)
async def queue_command(body: CommandIn, found: OnServer) -> CommandOut:
    return CommandOut.model_validate(await enqueue(found, body, needed_permission))


async def _machine_now(session: AsyncSession, server_id: uuid.UUID) -> str | None:
    """The machine of the box by its last heartbeat: what ``self-update`` is
    updating from (DM-221) -- nowhere else to be read once it is done."""
    state = await session.get(ServerState, server_id)
    return None if state is None else state.machine_version


async def enqueue(found: ServerScope, body: CommandIn, needed_of: Needed) -> Command:
    """The command, checked and queued: the one way into the queue (changed by
    DM-158: "apply" of a passport goes this way too, ``needed_of`` naming its
    own permission, ``passport`` -- PRIMER-PANEL-TZ-1, the action table)."""
    scope, server = found.scope, found.server
    verb = VERBS.get(body.verb)
    if verb is None:
        raise PanelError(ErrorClass.INVALID, f"{body.verb} is no verb of the machine")
    try:
        verb.args.model_validate(body.args)
    except ValidationError as error:
        raise PanelError(ErrorClass.INVALID, f"the arguments of {body.verb}") from error
    refusal = not_a_button(body.verb, body.args)
    if refusal is not None:
        raise PanelError(ErrorClass.INVALID, refusal)
    needed = needed_of(body.verb, body.args, server.role)
    if needed is not None and needed not in scope.permissions:
        raise PanelError(ErrorClass.FORBIDDEN, f"The permission {needed} is needed")
    # Changed by DM-155: the destructive actions are the table of
    # app.agent.verbs (db restore and the resets of seed too), confirmed by
    # the server's name (changed by DM-229: put by the Panel after the
    # person's tick); on prod every action but reading is confirmed.
    is_destructive = destructive(body.verb, body.args)
    if is_destructive:
        if not body.confirmed:
            raise PanelError(
                ErrorClass.CONFLICT, "A destructive command is confirmed first"
            )
        if body.args.get(CONFIRM) != server.name:
            raise PanelError(ErrorClass.INVALID, "confirm is the server's name")
    elif body.args.get(CONFIRM) is not None:
        raise PanelError(ErrorClass.INVALID, "confirm goes with a destructive command")
    if needs_sure(body.verb, body.args, server.role) and not body.confirmed:
        raise PanelError(ErrorClass.CONFLICT, "A command on prod is confirmed first")
    # self-update (DM-218): a box whose agent has no such verb is refused
    # here; a release below the box's machine is a rollback, confirmed
    state = await scope.session.get(ServerState, server.id)
    machine = None if state is None else state.machine_version
    cannot = no_self_update(body.verb, machine)
    if cannot is not None:
        raise PanelError(ErrorClass.INVALID, cannot)
    if rolls_back(body.verb, body.args, machine) and not body.confirmed:
        raise PanelError(
            ErrorClass.CONFLICT, "A rollback of the machine is confirmed first"
        )
    await expire_taken(scope.session, server.id)
    command = Command(
        server_id=server.id,
        verb=body.verb,
        args=body.args,
        requested_by=scope.actor.user_id,
        confirmed_at=datetime.now(UTC) if is_destructive else None,
        state=CommandState.QUEUED.value,
        machine_from=await _machine_now(scope.session, server.id)
        if body.verb == SELF_UPDATE
        else None,
    )
    scope.session.add(command)
    await scope.session.flush()
    await scope.session.refresh(command)
    record(
        scope.session,
        actor_kind=ActorKind.USER,
        actor_id=scope.actor.user_id,
        project_id=scope.project.id,
        action="command.queue",
        object_kind="command",
        object_id=str(command.id),
        details={
            "server_id": str(server.id),
            "verb": body.verb,
            "confirmed": body.confirmed,
        },
    )
    return command


@router.get("/servers/{server_id}/commands")
async def list_commands(
    found: AboutServer, core: Annotated[Core, Depends(get_core)]
) -> list[CommandOut]:
    async with core.sessions() as session, session.begin():
        await expire_taken(session, found.server.id)
    rows = await found.scope.session.scalars(
        select(Command)
        .where(Command.server_id == found.server.id)
        .order_by(Command.requested_at)
    )
    return [CommandOut.model_validate(row) for row in rows]


@router.get("/servers/{server_id}/commands/{command_id}")
async def one_command(
    command_id: uuid.UUID,
    found: AboutServer,
    core: Annotated[Core, Depends(get_core)],
) -> CommandOut:
    """One command of the server (DM-229): what the screen after a button
    waits on -- the server takes it, refuses it, or makes a run of it. A
    command of another server is ``not_found``, as one that does not exist."""
    async with core.sessions() as session, session.begin():
        await expire_taken(session, found.server.id)
    row = await found.scope.session.scalar(
        select(Command).where(
            Command.id == command_id, Command.server_id == found.server.id
        )
    )
    if row is None:
        raise PanelError(ErrorClass.NOT_FOUND, "Not found")
    return CommandOut.model_validate(row)


@router.get("/servers/{server_id}/copies")
async def list_copies(found: AboutServer) -> list[Copy]:
    """The copies of the server's databases its verdicts name (DM-229)."""
    return await copies(found.scope.session, found.server)


@router.get("/servers/{server_id}/releases")
async def list_releases(found: AboutServer) -> Releases:
    """The server's release now and before, and the tags deployed in its
    project (DM-229)."""
    return await releases(found.scope.session, found.server)


RUNS_SHOWN = 50


class RunOut(BaseModel):
    run_id: str
    verb: str | None
    actor: dict[str, object] | None
    started_at: str | None
    ended_at: str | None
    outcome: str | None
    verdict: dict[str, object] | None
    running: bool
    started_by: StartedBy  # DM-221
    # DM-238: what it acted on and what it found -- the history says it in words
    args: dict[str, object] | None
    findings: Findings | None


@router.get("/servers/{server_id}/runs")
async def list_runs(found: AboutServer) -> list[RunOut]:
    """The server's last runs, the last first; a run with no end and no
    verdict is running."""
    rows = await found.scope.session.execute(
        select(Run, Verdict.body, Verdict.verified)
        .outerjoin(Verdict, Verdict.run_id == Run.run_id)
        .where(Run.server_id == found.server.id)
        .order_by(Run.started_at.desc().nulls_last(), Run.run_id.desc())
        .limit(RUNS_SHOWN)
    )
    found_rows = rows.all()
    who = await started_by(found.scope.session, [run for run, _, _ in found_rows])
    return [
        RunOut(
            run_id=run.run_id,
            verb=run.verb,
            actor=run.actor,
            started_at=run.started_at,
            ended_at=run.ended_at,
            outcome=run.outcome,
            verdict=None
            if body is None
            else {"result": str(body.get("result")), "verified": verified},
            running=run.ended_at is None and body is None,
            started_by=who[run.run_id],
            args=_args_of(body),
            findings=findings_of(body),
        )
        for run, body, verified in found_rows
    ]


def _args_of(body: dict[str, object] | None) -> dict[str, object] | None:
    """The arguments the run was given, as its verdict says (DM-238: the
    history names what a run acted on -- "a copy of the database of X")."""
    args = None if body is None else body.get("args")
    return args if isinstance(args, dict) else None


class ButtonOut(BaseModel):
    verb: str
    preset: dict[str, object]
    schema_: dict[str, object] = Field(serialization_alias="schema")
    positionals: list[str]
    sure: bool
    name: str
    destructive_options: dict[str, list[object]]
    sure_below: str | None
    """The field whose release below the box's machine asks "are you sure?"
    (DM-218: ``tag`` of ``self-update``); ``None`` -- none."""


@router.get("/servers/{server_id}/verbs", response_model_by_alias=True)
async def list_buttons(found: AboutServer) -> list[ButtonOut]:
    """The buttons the person has on the server (``app.agent.verbs``)."""
    return [
        ButtonOut(
            verb=button.verb,
            preset=button.preset,
            schema_=button.schema,
            positionals=button.positionals,
            sure=button.sure,
            name=button.name,
            destructive_options=button.destructive_options,
            sure_below=button.sure_below,
        )
        for button in buttons(found.server.role, found.scope.permissions)
    ]
