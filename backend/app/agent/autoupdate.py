"""A test server updated to the head of its branch without the Panel's screen
(DM-325, the owner's word 17.12; a request of a product's line).

    GET    /api/v1/servers/{id}/auto-update         any member
    PUT    /api/v1/servers/{id}/auto-update         deploy_test -- the branch,
                                                    the daily time; made with
                                                    its token the first time
    POST   /api/v1/servers/{id}/auto-update/token   deploy_test -- "New"
    DELETE /api/v1/servers/{id}/auto-update         deploy_test -- "Revoke"
    POST   /hook/update                             the token -- "update now"
    GET    /hook/update                             the token -- its answer

- **The token** (``AutoUpdate``, one per server) is shown to the people of
  the Panel as it is (the owner's word 0.3). It can do one thing: queue
  ``update`` of its server -- the command of "Apply on the server" -- on
  behalf of the person who made it, with that person's permission of an
  update (``deploy_test``); "New" replaces it, "Revoke" takes it -- the old
  one is ``unauthorized`` from then on. Sent as ``Authorization: Bearer``;
  the address is outside ``/api/v1``: a caller has no cookie and no Origin.
- **The branch**: when the passport's ``product.ref`` is not the token's
  branch, the Panel writes the branch into the passport first (one version
  up, checked by the machine's loader); the machine takes the branch's head
  itself, and says "nothing new" as a green run (the machine's DM-325).
- **A test server alone**: a server of another role is ``conflict``
  (``not-test``) -- on making the token and on each call (a role changes).
- **One at a time**: under the lock of the project's row (every writer of a
  server takes it first), a command of the
  server queued or taken (after the lazy expiry) or the box's lock held -- the
  answer is ``conflict`` with ``already-running`` and the state of the last
  update; nothing is queued.
- **Daily**: a round of the Panel's worker (``daily_round``) queues the same
  for each server whose time of the day (UTC) has come and whose day has not
  had its update yet; a day the update could not be queued (a run going) is
  tried again in the next round; a day the Panel slept through is not
  caught up the next day.
- **The answer** ``{state, reason, commit, run_url}`` of the last update the
  token or the schedule queued: ``none`` -- never one; ``running`` -- queued,
  taken or its run going; ``done`` -- a green verdict, ``commit`` the one its
  run stood up (``head`` of ``fetch_root``; nothing new -- the same, green);
  ``failed`` -- a red verdict (the passport refused by ``product_fit`` before
  anything stopped), the refusal of the box (a second update while one runs:
  ``box-busy``) or an expiry, ``reason`` the machine's code and words whole.
"""

import logging
import re
import secrets as tokens
import uuid
from datetime import UTC, datetime, time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pridem.report.catalog import Value, text
from pridem.report.refusal import BUSY, REFUSAL, Busy
from pridem.report.refusal import words as refusal_words
from pridem.verbs.report import machine_catalog
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.actor import Actor
from app.access.models import User
from app.access.rules import Rule, ServerRead, ServerScope, ServerWrite, write_scope
from app.agent.models import AutoUpdate, Command, CommandState, ServerState, Verdict
from app.agent.people import CommandIn, enqueue
from app.agent.queue import expire_taken
from app.agent.verbs import needed_permission
from app.audit.models import ActorKind
from app.audit.service import record
from app.core.errors import ErrorClass, PanelError
from app.core.state import Core, get_core
from app.ops.router import _edit
from app.passports.store import stored
from app.projects.models import Project, Server
from app.runs.findings import findings_of

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/servers/{server_id}/auto-update")
hook_router = APIRouter(prefix="/hook")

Reading = Annotated[ServerScope, Depends(ServerRead())]
Writing = Annotated[ServerScope, Depends(ServerWrite())]
CoreOf = Annotated[Core, Depends(get_core)]

PREFIX = "pu_"
BRANCH = r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,199}$"
BEARER = re.compile(r"^Bearer (pu_[A-Za-z0-9_-]{20,60})$")
TEST = "test"
UPDATE = "update"
NOT_TEST = "not-test"
ALREADY = "already-running"
NO_PASSPORT = "no-passport"


def new_token() -> str:
    return PREFIX + tokens.token_urlsafe(32)


# --- the answer -------------------------------------------------------------

State = Literal["none", "running", "done", "failed"]


class Reason(BaseModel):
    code: str
    step: str | None = None
    words: str


class Answer(BaseModel):
    state: State
    reason: Reason | None = None
    commit: str | None = None
    run_url: str | None = None


def _link(core: Core, server_id: uuid.UUID, command: Command) -> str:
    origin = core.settings.frontend_origin
    if command.run_id is not None:
        return f"{origin}/servers/{server_id}/runs/{command.run_id}"
    return f"{origin}/servers/{server_id}/commands/{command.id}"


def _value(found: object) -> Value:
    """A parameter of a reason as the machine's catalog says it: its lists and
    mappings too (``product_fit``'s domains, options, asked, params)."""
    if found is None or isinstance(found, bool | int | float | str):
        return found
    if isinstance(found, list):
        return [_value(item) for item in found]
    if isinstance(found, dict):
        return {str(key): _value(item) for key, item in found.items()}
    return str(found)


def _words(code: str, params: dict[str, object]) -> str:
    what = params.pop("what", None)
    return text(
        machine_catalog(),
        code,
        {key: _value(found) for key, found in params.items()},
        None if what is None else str(what),
    )


FETCH_ROOT = "fetch_root"
"""The step whose fact names the commit of the release (the machine's
``head``; DM-325 of v0.1.28: with ``new`` -- false, "nothing new")."""


def commit_of(body: dict[str, object]) -> str | None:
    """The commit a green run stood up: ``head`` of its ``fetch_root``."""
    found = findings_of(body)
    for step in found.steps if found else []:
        if step.name == FETCH_ROOT and step.verify:
            head = step.verify.get("head")
            return head if isinstance(head, str) else None
    return None


def failed_of(body: dict[str, object]) -> Reason:
    """The first failed step of a red verdict, its code and words whole."""
    found = findings_of(body)
    for step in found.steps if found else []:
        if step.status == "failed" and step.reason:
            params = dict(step.reason)
            code = str(params.pop("code", "unknown"))
            return Reason(
                code=code, step=f"{step.stack}/{step.name}", words=_words(code, params)
            )
    return Reason(code="red", words="the run ended red")


def refused_of(command: Command) -> Reason:
    """A command refused before its run: the machine's refusal
    (``cli-refusal.v1``) by its code and words -- ``box-busy`` with the run
    that holds the box (a second update, DM-325) --; none said -- the
    agent's own code."""
    try:
        found = REFUSAL.validate_python(command.refusal_reason)
    except ValidationError:
        code = command.refusal or "refused"
        return Reason(code=code, words=f"the server refused it: {code}")
    if isinstance(found, Busy):
        holder = found.holder
        busy = (
            f"{holder.verb} {holder.run_id} since {holder.since}"
            if holder is not None
            else (found.holder_unread or "")
        )
        return Reason(code=found.refused, words=refusal_words(BUSY, {"busy": busy}))
    return Reason(code=found.refused, words=refusal_words(found.refused, found.params))


async def answer_of(
    session: AsyncSession, core: Core, row: AutoUpdate | None
) -> Answer:
    """The state of the last update of the token (module docstring)."""
    command = (
        None
        if row is None or row.last_command_id is None
        else await session.get(Command, row.last_command_id)
    )
    if row is None or command is None:
        return Answer(state="none")
    link = _link(core, row.server_id, command)
    if command.state in (CommandState.QUEUED.value, CommandState.TAKEN.value):
        return Answer(state="running", run_url=link)
    if command.state == CommandState.DONE.value and command.run_id is not None:
        body = await session.scalar(
            select(Verdict.body).where(Verdict.run_id == command.run_id)
        )
        if body is not None and body.get("result") == "green":
            return Answer(state="done", commit=commit_of(body), run_url=link)
        if body is not None:
            return Answer(state="failed", reason=failed_of(body), run_url=link)
    if command.state == CommandState.REFUSED.value:
        return Answer(state="failed", reason=refused_of(command), run_url=link)
    return Answer(
        state="failed",
        reason=Reason(code=command.state, words=f"the update {command.state}"),
        run_url=link,
    )


# --- one update -------------------------------------------------------------


WORDS = {
    NOT_TEST: "the server is not a test server: an auto-update is a test server's",
    ALREADY: "an update or another run is going on the server: nothing is queued",
    NO_PASSPORT: "the server has no passport in the Panel",
}


class RefusedError(PanelError):
    """A call refused (``conflict``) with the state of the last update and
    its own reason: the caller reads one form whatever the answer."""

    def __init__(self, code: str, last: Answer) -> None:
        super().__init__(ErrorClass.CONFLICT, WORDS[code])
        self.answer = last.model_copy(
            update={
                "state": "running" if code == ALREADY else last.state,
                "reason": Reason(code=code, words=WORDS[code]),
            }
        )


async def _actor(session: AsyncSession, core: Core, user_id: uuid.UUID) -> Actor:
    user = await session.get(User, user_id)
    if user is None or user.deactivated_at is not None:
        raise PanelError(ErrorClass.FORBIDDEN, "the token's maker has no account")
    return Actor(
        user_id=user.id,
        telegram_id=user.telegram_id,
        is_superadmin=user.telegram_id == core.settings.superadmin_telegram_id,
    )


async def running(session: AsyncSession, server_id: uuid.UUID) -> bool:
    """A command of the server queued or taken, or the box's lock held."""
    await expire_taken(session, server_id)
    found = await session.scalar(
        select(Command.id)
        .where(
            Command.server_id == server_id,
            Command.state.in_([CommandState.QUEUED.value, CommandState.TAKEN.value]),
        )
        .limit(1)
    )
    if found is not None:
        return True
    state = await session.get(ServerState, server_id, populate_existing=True)
    return bool(state is not None and state.lock_open_by)


async def update_now(
    session: AsyncSession, core: Core, row: AutoUpdate, via: str
) -> Answer:
    """The update of the token's server, queued once (module docstring); the
    caller's transaction holds the locks -- the project's, then the
    passport's -- the order of every writer of a server."""
    actor = await _actor(session, core, row.made_by)
    try:
        found = await write_scope(session, actor, row.server_id)
    except PanelError as error:
        if error.error_class is ErrorClass.NOT_FOUND:
            raise PanelError(
                ErrorClass.FORBIDDEN, "the token's maker no longer sees the server"
            ) from error
        raise
    # the project's row, locked by ``write_scope``, serialises every writer of
    # its servers: the server's row is read anew under it
    server = await session.scalar(
        select(Server)
        .where(Server.id == row.server_id)
        .execution_options(populate_existing=True)
    )
    if server is None or server.role != TEST:
        raise RefusedError(NOT_TEST, await answer_of(session, core, row))
    if await running(session, server.id):
        raise RefusedError(ALREADY, await answer_of(session, core, row))
    needed = needed_permission(UPDATE, {}, server.role)
    if needed is not None and needed not in found.scope.permissions:
        raise PanelError(ErrorClass.FORBIDDEN, f"The permission {needed} is needed")
    now = await stored(session, server.id)
    if now is None:
        raise RefusedError(NO_PASSPORT, await answer_of(session, core, row))
    product = now.plain.data.get("product")
    ref = product.get("ref") if isinstance(product, dict) else None
    if ref != row.branch:
        await _edit(
            found, core, now.row.version, ("product", "ref"), row.branch, need=None
        )
    command = await enqueue(
        found,
        CommandIn(verb=UPDATE, args={}, confirmed=True),
        needed_permission,
    )
    row.last_command_id = command.id
    record(
        session,
        actor_kind=ActorKind.USER,
        actor_id=actor.user_id,
        project_id=found.scope.project.id,
        action="auto-update.queue",
        object_kind="command",
        object_id=str(command.id),
        details={"server_id": str(server.id), "via": via, "branch": row.branch},
    )
    return Answer(state="running", run_url=_link(core, server.id, command))


# --- the address ------------------------------------------------------------


class UpdateToken(Rule):
    """The rule of the address: a token of an auto-update in ``Authorization:
    Bearer`` -- its form here, its row in the route's transaction."""

    async def __call__(self, request: Request) -> str:
        found = BEARER.match(request.headers.get("authorization", ""))
        if found is None:
            raise PanelError(ErrorClass.UNAUTHORIZED, "a token of an auto-update")
        return found[1]


Token = Annotated[str, Depends(UpdateToken())]


async def _row_of(session: AsyncSession, token: str) -> AutoUpdate:
    row = await session.scalar(select(AutoUpdate).where(AutoUpdate.token == token))
    if row is None:
        raise PanelError(ErrorClass.UNAUTHORIZED, "a token of an auto-update")
    return row


@hook_router.post("/update", status_code=202, response_model=Answer)
async def call_update(token: Token, core: CoreOf) -> Answer | JSONResponse:
    """ "Update now" (module docstring); a refusal of ``RefusedError`` -- 409 with
    the answer's form, its reason the refusal's."""
    try:
        async with core.sessions() as session, session.begin():
            row = await _row_of(session, token)
            return await update_now(session, core, row, "token")
    except RefusedError as refused:
        return JSONResponse(status_code=409, content=refused.answer.model_dump())


@hook_router.get("/update")
async def read_update(token: Token, core: CoreOf) -> Answer:
    """The state of the last update (module docstring)."""
    async with core.sessions() as session, session.begin():
        row = await _row_of(session, token)
        await expire_taken(session, row.server_id)
        return await answer_of(session, core, row)


# --- the block of the server's page -------------------------------------------


class Block(BaseModel):
    token: str
    branch: str
    daily_at: str | None
    address: str
    last: Answer


class BlockIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    branch: str = Field(pattern=BRANCH)
    daily_at: Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")] | None


def _clock(at: time | None) -> str | None:
    return None if at is None else at.strftime("%H:%M")


async def _block(session: AsyncSession, core: Core, row: AutoUpdate) -> Block:
    return Block(
        token=row.token,
        branch=row.branch,
        daily_at=_clock(row.daily_at),
        address=f"{core.settings.api_origin}/hook/update",
        last=await answer_of(session, core, row),
    )


def _may(found: ServerScope) -> None:
    if found.server.role != TEST:
        raise PanelError(ErrorClass.CONFLICT, NOT_TEST)
    needed = needed_permission(UPDATE, {}, found.server.role)
    if needed is not None and needed not in found.scope.permissions:
        raise PanelError(ErrorClass.FORBIDDEN, f"The permission {needed} is needed")


def _audit(found: ServerScope, action: str, details: dict[str, object]) -> None:
    record(
        found.scope.session,
        actor_kind=ActorKind.USER,
        actor_id=found.scope.actor.user_id,
        project_id=found.scope.project.id,
        action=action,
        object_kind="server",
        object_id=str(found.server.id),
        details=details,
    )


@router.get("")
async def read_block(found: Reading, core: CoreOf) -> Block | None:
    """The token, its branch and time, the address; ``None`` -- none made."""
    session = found.scope.session
    row = await session.get(AutoUpdate, found.server.id)
    return None if row is None else await _block(session, core, row)


@router.put("")
async def save_block(body: BlockIn, found: Writing, core: CoreOf) -> Block:
    """The branch and the daily time; the token made the first time."""
    _may(found)
    session = found.scope.session
    row = await session.get(AutoUpdate, found.server.id, with_for_update=True)
    at = None if body.daily_at is None else time.fromisoformat(body.daily_at)
    if row is None:
        row = AutoUpdate(
            server_id=found.server.id,
            token=new_token(),
            branch=body.branch,
            daily_at=at,
            made_by=found.scope.actor.user_id,
        )
        session.add(row)
    else:
        if row.daily_at != at:
            row.last_day = None  # a new time: today's update not had yet
        row.branch, row.daily_at = body.branch, at
    await session.flush()
    _audit(
        found, "auto-update.save", {"branch": body.branch, "daily_at": body.daily_at}
    )
    return await _block(session, core, row)


@router.post("/token")
async def renew_token(found: Writing, core: CoreOf) -> Block:
    """ "New": the token replaced; the old one is refused from now on."""
    _may(found)
    session = found.scope.session
    row = await session.get(AutoUpdate, found.server.id, with_for_update=True)
    if row is None:
        raise PanelError(ErrorClass.NOT_FOUND, "no auto-update of the server")
    row.token, row.made_by = new_token(), found.scope.actor.user_id
    await session.flush()
    _audit(found, "auto-update.token", {})
    return await _block(session, core, row)


@router.delete("", status_code=204)
async def revoke(found: Writing) -> None:
    """ "Revoke": the token, its branch and time taken."""
    _may(found)
    gone = await found.scope.session.execute(
        delete(AutoUpdate).where(AutoUpdate.server_id == found.server.id)
    )
    if not gone.rowcount:  # type: ignore[attr-defined]
        raise PanelError(ErrorClass.NOT_FOUND, "no auto-update of the server")
    _audit(found, "auto-update.revoke", {})


# --- daily ------------------------------------------------------------------


def due(row: AutoUpdate, now: datetime) -> bool:
    """The time of the day has come and the day has had no update yet."""
    if row.daily_at is None:
        return False
    today = now.astimezone(UTC).date()
    return (row.last_day is None or row.last_day < today) and (
        now.astimezone(UTC).time() >= row.daily_at
    )


async def daily_round(core: Core, now: datetime | None = None) -> list[uuid.UUID]:
    """The daily updates whose time has come, each queued once in its own
    transaction; the servers they were queued for."""
    moment = now or datetime.now(UTC)
    async with core.sessions() as session:
        rows = (
            await session.scalars(
                select(AutoUpdate).where(AutoUpdate.daily_at.is_not(None))
            )
        ).all()
        candidates = [row.server_id for row in rows if due(row, moment)]
    queued: list[uuid.UUID] = []
    for server_id in candidates:
        async with core.sessions() as session, session.begin():
            # the project's row first -- the lock every writer of a server
            # takes first --, then the row read anew under it
            await session.scalar(
                select(Project.id)
                .join(Server, Server.project_id == Project.id)
                .where(Server.id == server_id)
                .with_for_update(of=Project)
            )
            row = await session.get(AutoUpdate, server_id, populate_existing=True)
            if row is None or not due(row, moment):
                continue  # revoked, or another round queued it meanwhile
            try:
                async with session.begin_nested():
                    await update_now(session, core, row, "schedule")
            except PanelError as error:
                logger.info(
                    "a daily update was not queued: %s",
                    error.message,
                    extra={
                        "event": "auto_update.not_queued",
                        "ctx": {"server_id": str(server_id), "said": error.message},
                    },
                )
                continue
            row.last_day = moment.astimezone(UTC).date()
            queued.append(server_id)
    return queued
