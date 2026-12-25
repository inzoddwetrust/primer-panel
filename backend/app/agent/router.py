"""The paths of the agent, ``/agent/v1/`` (contract 4, ``PRIMER-PANEL-TZ-2``).

Bodies and answers are the models of contract 4 (``pridem.protocol``) --
no copy here: the body is read raw (the signature covers its bytes) and
parsed by the contract's model. Every path but the registration is under the
rule ``BoxSigned``; the registration is ``Public``: the one-time token is its
credential (gate DM-153, R5).
"""

import hashlib
import json
import math
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Path, Request, Response
from fastapi.responses import JSONResponse
from pridem.protocol import (
    Command as CommandMessage,
)
from pridem.protocol import (
    CommandKeyAsked,
    CommandRefusal,
    CommandStopped,
    EventBatch,
    EventsAccepted,
    Heartbeat,
    HistoryAccepted,
    HistoryBatch,
    PassportDelivery,
    RegisterRequest,
    RegisterResponse,
    VerdictEnvelope,
)
from pridem.report.schema import RUN_ID
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.rules import Public
from app.agent import queue, runs
from app.agent.box import AgentRefusalError, BoxRequest, BoxSigned, protocol_of
from app.agent.connect import after_register, connect_box
from app.agent.models import Command, CommandState, RegistrationToken, ServerState
from app.agent.signature import KeyFormError, public_key
from app.agent.tolerant import read_known
from app.agent.verbs import reads_attended
from app.audit.models import ActorKind
from app.audit.service import record
from app.config import Settings
from app.core.client_ip import client_ip
from app.core.database import get_db_session
from app.core.errors import ErrorClass, PanelError
from app.core.ratelimit import rate_limit
from app.core.state import Core, get_core, get_settings
from app.ops.passport import recipients_of
from app.passports.models import Passport
from app.projects.models import Server

router = APIRouter(prefix="/agent/v1")

Box = Annotated[BoxRequest, Depends(BoxSigned())]
Anybody = Annotated[None, Depends(Public())]
Writer = Annotated[AsyncSession, Depends(get_db_session)]

HEARTBEAT_S = 30
FULL_STATE_S = 300
POLL_S = 60
"""The intervals the Panel gives a box (``PRIMER-PANEL-TZ-2`` sections 5, 6)."""


def _finite(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError(f"{text} is beyond a number of JSON")
    return value


def _no_constant(name: str) -> float:
    raise ValueError(f"{name} is no number of JSON")


def _parsed[M: BaseModel](model: type[M], body: bytes) -> M:
    """``body`` by ``model`` of contract 4. A number that is none -- ``NaN``,
    an infinity, ``1e400`` -- is refused here, with the rest that is not of
    the contract (DM-210): the models take it for a float, and the table,
    which is JSON, does not hold it -- that was a 500 of the box's every
    retry, not a refusal. Changed by DM-293: keys the pinned machine's model
    does not know are passed over (``app.agent.tolerant``)."""
    try:
        json.loads(body, parse_float=_finite, parse_constant=_no_constant)
        # changed by DM-293: a field of a newer machine is passed over
        return read_known(model, body)
    except ValueError as error:  # a ValidationError is one
        raise PanelError(ErrorClass.INVALID, "the body is not of contract 4") from error


def _moment(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@router.post(
    "/register",
    status_code=201,
    # a public route: one-time tokens are tried here (DM-212)
    dependencies=[Depends(rate_limit("register", limit=10, window_s=60))],
)
async def register(
    request: Request,
    _: Anybody,
    session: Writer,
    settings: Annotated[Settings, Depends(get_settings)],
    core: Annotated[Core, Depends(get_core)],
    tasks: BackgroundTasks,
) -> RegisterResponse:
    """A box takes the server its passport made (changed by DM-241): the token
    is the token of one server, waiting for its box; the box brings its keys
    -- the one its requests are signed with and its age key, which the Panel
    puts among its passport's recipients once this is answered
    (``app.agent.connect``), then queues ``install`` -- none for a server that
    runs already (DM-317). Changed by DM-406: a server reinstalled takes its
    new box the same way -- its old one was let go by ``reinstall``."""
    protocol_of(request)
    asked = _parsed(RegisterRequest, await request.body())
    try:
        public_key(asked.box_key_public)
    except KeyFormError as error:
        raise PanelError(ErrorClass.INVALID, str(error)) from error
    # the token is a secret of contract 4 (SecretStr since v0.1.10)
    digest = hashlib.sha256(asked.token.get_secret_value().encode()).hexdigest()
    token = await session.scalar(
        select(RegistrationToken)
        .where(RegistrationToken.token_hash == digest)
        .with_for_update()
    )
    if token is None or token.server_id is None:
        # DM-317: a token of a server that runs already registers no box
        # before the box's passport has made its server
        raise AgentRefusalError("token-unknown")
    if token.used_at is not None:
        raise AgentRefusalError("token-used")
    if token.expires_at <= datetime.now(UTC):
        raise AgentRefusalError("token-expired")
    # the token's row, then the server's: one order of locks (DM-241 gate)
    server = await session.scalar(
        select(Server).where(Server.id == token.server_id).with_for_update()
    )
    if server is None or server.box_id is not None:
        raise AgentRefusalError("token-used")
    server.box_id = str(uuid.uuid4())
    server.box_key_public = asked.box_key_public
    server.age_key_public = asked.age_key_public
    # DM-406: the base's clock, as the commands' ``requested_at`` -- the
    # install of this registration is the one asked after it
    server.registered_at = await session.scalar(select(func.clock_timestamp()))
    token.used_at = datetime.now(UTC)
    record(
        session,
        actor_kind=ActorKind.BOX,
        actor_id=server.id,
        project_id=server.project_id,
        action="server.register",
        object_kind="server",
        object_id=str(server.id),
        details={"name": server.name, "role": server.role},
    )
    await session.flush()
    after_register(tasks, core, server.id)
    return RegisterResponse(
        box_id=server.box_id,
        agent_url=f"{settings.api_origin}/agent/v1/",
        heartbeat_s=HEARTBEAT_S,
        full_state_s=FULL_STATE_S,
        poll_s=POLL_S,
        server_name=server.name,
    )


@router.get("/passport", response_model=PassportDelivery)
async def passport(box: Box, core: Annotated[Core, Depends(get_core)]) -> Response:
    """The box's passport (DM-241; changed by DM-246: from the Panel's
    base): the file made of the passport's version now, for the box's key
    among others; made now when it is behind (``connect_box``: what failed
    after the registration is done here). ``passport-none`` -- no passport in
    the base, or none made for this box's key."""
    server_id = box.server.id
    key = box.server.age_key_public
    await box.session.commit()  # the box's row let go: the file may take time
    if key is None or not await connect_box(core, server_id):
        raise AgentRefusalError("passport-none")
    async with core.sessions() as session:
        row = await session.get(Passport, server_id)
        content = None if row is None else row.sops_file
        fresh = row is not None and row.sops_version == row.version
    if content is None or not fresh or key not in recipients_of(content.encode()):
        raise AgentRefusalError("passport-none")
    delivery = PassportDelivery(passport=content)
    return JSONResponse(delivery.model_dump(mode="json"))


@router.post("/heartbeat", status_code=204)
async def heartbeat(box: Box, request: Request) -> Response:
    beat = _parsed(Heartbeat, box.body)
    values = {
        "last_heartbeat_at": datetime.now(UTC),
        # DM-310: the address the agent came from -- X-Real-IP of the Panel's
        # own nginx alone (``app.core.client_ip``), the peer otherwise
        "ip": client_ip(request),
        "measured_at": beat.measured_at,
        "machine_version": beat.machine_version,
        "protocol_version": box.protocol,
        "lock_open_by": beat.lock_open_by,
        "journals_without_verdict": beat.journals_without_verdict,
        "last_run_id": beat.last_run_id,
        "updated_at": datetime.now(UTC),
    }
    # by its aliases: the form box-state.v1 is ``schema``, not the model's
    # ``schema_`` (contract 4's BoxSnapshot does not dump by alias itself)
    snapshot = None if beat.state is None else beat.state.model_dump(mode="json")
    statement = insert(ServerState).values(
        server_id=box.server.id, snapshot=snapshot, **values
    )
    # A light heartbeat keeps the last full form; a full one replaces it.
    changed: dict[str, object] = dict(values)
    if snapshot is not None:
        changed["snapshot"] = snapshot
    await box.session.execute(
        statement.on_conflict_do_update(index_elements=["server_id"], set_=changed)
    )
    return Response(status_code=204)


@router.get("/commands/next", response_model=CommandMessage)
async def next_command(box: Box, core: Annotated[Core, Depends(get_core)]) -> Response:
    server_id = box.server.id
    told = await box.session.get(ServerState, server_id)
    machine = None if told is None else told.machine_version
    # the long-poll holds no transaction: the request's session ends here
    await box.session.commit()
    command = await queue.wait_for_command(core.sessions, server_id)
    if command is None:
        return Response(status_code=204)
    if command.taken_at is None:
        raise RuntimeError("a command given without the moment it was taken")
    # expires_at: the end of the time to take it up (PRIMER-PANEL-TZ-2 6, the
    # same EXPIRE_AFTER as the lazy expiry). Contract 4 reads no explicit
    # null: confirmed_at is given only when there is one (changed by DM-196).
    given: dict[str, object] = {
        "id": str(command.id),
        "verb": command.verb,
        "args": command.args,
        "expires_at": _moment(command.taken_at + queue.EXPIRE_AFTER),
    }
    if command.confirmed_at is not None:
        given["confirmed_at"] = _moment(command.confirmed_at)
    # DM-377: said only of a command nobody started, and only to a machine
    # that reads it
    if not command.attended and reads_attended(machine):
        given["attended"] = False
    message = CommandMessage.model_validate(given)
    return JSONResponse(message.model_dump(mode="json"))


@router.post("/commands/{command_id}/refusal", status_code=204)
async def refuse_command(command_id: uuid.UUID, box: Box) -> Response:
    refusal = _parsed(CommandRefusal, box.body)
    command = await box.session.scalar(
        select(Command).where(Command.id == command_id).with_for_update()
    )
    if command is None or command.server_id != box.server.id:
        raise AgentRefusalError("run-foreign")
    await box.session.execute(
        update(Command)
        .where(Command.id == command_id, Command.state == CommandState.TAKEN.value)
        # DM-241: why, as the machine says it (``cli-refusal.v1``)
        .values(
            state=CommandState.REFUSED.value,
            refusal=refusal.code,
            refusal_reason=None
            if refusal.reason is None
            else refusal.reason.model_dump(mode="json"),
        )
    )
    return Response(status_code=204)


@router.post("/commands/{command_id}/stopped", status_code=204)
async def command_stopped(command_id: uuid.UUID, box: Box) -> Response:
    """DM-312 (the machine's DM-309): ``stop-run`` signalled the run that held
    the box -- the command is done; the run stopped comes with its own red
    verdict (``interrupted``). Again -- nothing more. Another command, or one
    of another box, is ``run-foreign``."""
    stopped = _parsed(CommandStopped, box.body)
    command = await box.session.scalar(
        select(Command).where(Command.id == command_id).with_for_update()
    )
    if (
        command is None
        or command.server_id != box.server.id
        or command.verb != queue.STOP_RUN
    ):
        raise AgentRefusalError("run-foreign")
    if command.state != CommandState.DONE.value:
        command.state = CommandState.DONE.value
        record(
            box.session,
            actor_kind=ActorKind.BOX,
            actor_id=box.server.id,
            project_id=box.server.project_id,
            action="command.stopped",
            object_kind="command",
            object_id=str(command.id),
            details={"run_id": stopped.run_id},
        )
    return Response(status_code=204)


@router.post("/commands/{command_id}/key-asked", status_code=204)
async def key_asked(command_id: uuid.UUID, box: Box) -> Response:
    """DM-377: ``key-look`` reached the run that waits for a key -- the command
    is done; what the look says is a line of that run. Again -- nothing more.
    Another command, or one of another box, is ``run-foreign``."""
    asked = _parsed(CommandKeyAsked, box.body)
    command = await box.session.scalar(
        select(Command).where(Command.id == command_id).with_for_update()
    )
    if (
        command is None
        or command.server_id != box.server.id
        or command.verb != queue.KEY_LOOK
    ):
        raise AgentRefusalError("run-foreign")
    if command.state != CommandState.DONE.value:
        command.state = CommandState.DONE.value
        record(
            box.session,
            actor_kind=ActorKind.BOX,
            actor_id=box.server.id,
            project_id=box.server.project_id,
            action="command.key_asked",
            object_kind="command",
            object_id=str(command.id),
            details={"run_id": asked.run_id},
        )
    return Response(status_code=204)


RunIdPath = Annotated[str, Path(pattern=f"^{RUN_ID.pattern}$")]
"""A run id of the pinned machine's form (contract 2): another form is 422,
not a key too long for its column (DM-212)."""


@router.post("/runs/{run_id}/events")
async def events(run_id: RunIdPath, box: Box) -> EventsAccepted:
    batch = _parsed(EventBatch, box.body)
    last = await runs.keep_events(box.session, box.server.id, run_id, batch)
    return EventsAccepted(last_seq=last)


@router.post("/runs/{run_id}/verdict", status_code=204)
async def verdict(
    run_id: RunIdPath, box: Box, core: Annotated[Core, Depends(get_core)]
) -> Response:
    envelope = _parsed(VerdictEnvelope, box.body)
    signed = json.loads(box.body)["verdict"]
    superadmin = core.settings.superadmin_telegram_id
    await runs.keep_verdict(
        box.session, box.server, run_id, envelope, signed, superadmin
    )
    return Response(status_code=204)


@router.post("/history")
async def history(
    box: Box, core: Annotated[Core, Depends(get_core)]
) -> HistoryAccepted:
    batch = _parsed(HistoryBatch, box.body)
    raw = json.loads(box.body)["envelopes"]
    superadmin = core.settings.superadmin_telegram_id
    held = [
        await runs.keep_verdict(
            box.session,
            box.server,
            envelope.verdict.run_id,
            envelope,
            item["verdict"],
            superadmin,
        )
        for envelope, item in zip(batch.envelopes, raw, strict=True)
    ]
    return HistoryAccepted(run_ids=held)
