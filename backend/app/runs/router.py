"""A run's page and its stream (DM-156).

- ``GET /api/v1/servers/{server_id}/runs/{run_id}`` -- the run, its state
  (``app.runs.status``), its verdict, the report for an LLM the box sent in
  the envelope (``report_llm``, byte for byte -- the Panel builds none, R-15)
  and what "repeat" queues, if anything; its wait for a key (DM-159).
- ``GET /api/v1/servers/{server_id}/key-wait`` -- the wait for a key of the
  server's running run, for its card (DM-159); ``null`` -- none.
- ``GET /api/v1/streams/servers/{server_id}/runs/{run_id}`` -- its lines as
  server-sent events, as they come: ``id`` is the line's ``seq``,
  ``event: line`` its body as the box sent it; ``event: status`` when the
  state changes; ``event: key`` when the run's wait for a key changes --
  the first one as soon as there is a wait, a stream that comes back gets it
  first; a run that never waits sends none (``app.runs.keys``, DM-159); a
  keepalive comment every ``KEEPALIVE_S``. It goes on from
  ``Last-Event-ID``; only lines one after another are sent -- a gap waits for
  its line (PRIMER-PANEL-TZ-2 7). It closes when the run is finished or
  abandoned, or when the client goes. Every ask of the database is a short
  session of its own, once a ``POLL_S``: the request's session closed before
  the first byte; no transaction lives while the stream does. The path
  ``/api/v1/streams/`` has its own knobs on the route (``primer.yaml``:
  ``buffering: false``, ``read_timeout: 120s``, DM-147).

"Repeat" queues the verb and the arguments of the run's journal header --
only when its verb is a verb of the registry and its arguments, ``confirm``
aside, pass that verb's model: the machine writes some headers in a form of
their own (``db reset``, ``ssl renew``, ``seed --list``), and the Panel does
not translate them. A destructive one asks the tick again (DM-229). Changed by
DM-202: and only when the verb with them is a button
(``app.agent.verbs.not_a_button``) -- a header of ``register``, or of a run
given a file of the box (``--passport``), offers no repeat the queue refuses.
"""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator, Callable, Coroutine, Sequence
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pridem.verbs import VERBS
from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.access.rules import ServerRead, ServerScope
from app.agent.again import KEY_CHECK
from app.agent.models import Event, Run, ServerState, Verdict
from app.agent.releases import known
from app.agent.verbs import (
    CONFIRM,
    KEY_LOOK,
    MACHINE_PIN,
    STOP_RUN,
    destructive,
    needed_permission,
    needs_sure,
    not_a_button,
    rolls_back,
)
from app.core.errors import ErrorClass, PanelError
from app.core.state import Core, get_core
from app.projects.models import Server
from app.runs.findings import Findings, findings_of
from app.runs.keys import CardKeyWait, KeyWait, key_wait, running_run
from app.runs.status import ENDED, RunStatus, begun_at, run_status
from app.runs.who import (
    SELF_UPDATE,
    MachineUpdate,
    StartedBy,
    machine_from,
    started_by,
)

router = APIRouter(prefix="/api/v1")

POLL_S = 1.0
KEEPALIVE_S = 15.0

AboutServer = Annotated[ServerScope, Depends(ServerRead())]


class VerdictRef(BaseModel):
    result: str
    exit_code: int
    finished: str
    verified: bool


class Repeat(BaseModel):
    verb: str
    args: dict[str, object]
    sure: bool
    name: bool


class Progress(BaseModel):
    """How far a run is, by its own lines (DM-246, the board "Установка"):
    the steps that ended, and the one running now (its name and stack) --
    none between two steps. Changed by DM-252: and its ``index`` and
    ``total`` of the main phase, as the machine says them since DM-250."""

    done: int
    current: dict[str, object] | None


def progress_of(lines: list[tuple[int, object]]) -> Progress:
    done = 0
    current: dict[str, object] | None = None
    for _, line in lines:
        if not isinstance(line, dict):
            continue
        kind = line.get("event")
        if kind == "step_started":
            current = {"name": line.get("name"), "stack": line.get("stack")}
            # DM-252 (the machine's DM-250): "step N of M" of the main phase
            for part in ("index", "total"):
                if isinstance(line.get(part), int):
                    current[part] = line[part]
        elif kind == "step_finished":
            done += 1
            current = None
    return Progress(done=done, current=current)


class RunPage(BaseModel):
    run_id: str
    server_name: str
    verb: str | None
    actor: dict[str, object] | None
    started_at: str | None
    ended_at: str | None
    outcome: str | None
    status: RunStatus
    verdict: VerdictRef | None
    report_llm: str | None
    repeat: Repeat | None
    last_seq: int
    key_wait: KeyWait | None
    # DM-221: who started it; what a machine update changed
    started_by: StartedBy
    machine_update: MachineUpdate | None
    # DM-229: the verdict's steps with their facts; None -- no verdict yet
    findings: Findings | None = None
    # DM-246 (the board "Установка"): how far the run is, by its lines
    progress: Progress | None = None
    # DM-312: "Stop the run" -- the run runs and the person may stop it;
    # "Check the key" of a run that is over (red without access: a machine
    # before v0.1.34, an automatic update) -- it came from the queue, and the
    # person may look at the keys (key-check runs it again once green)
    can_stop: bool = False
    # DM-377: "Check the key" of a run that waits for one -- the run runs and
    # the person may press
    can_key_look: bool = False
    can_key_check: bool = False


async def _state_of(session: AsyncSession, server_id: uuid.UUID, run: Run) -> RunStatus:
    state = await session.get(ServerState, server_id)
    server = await session.get(Server, server_id)
    return run_status(
        begun=begun_at(run.started_at, run.run_id),
        registered_at=None if server is None else server.registered_at,
        run_id=run.run_id,
        ended=run.ended_at is not None,
        heartbeat_at=None if state is None else state.last_heartbeat_at,
        journals_without_verdict=[]
        if state is None
        else state.journals_without_verdict,
        lock_open_by=[] if state is None else state.lock_open_by,
        now=datetime.now(UTC),
    )


async def _run(session: AsyncSession, server_id: uuid.UUID, run_id: str) -> Run:
    run = await session.get(Run, run_id)
    if run is None or run.server_id != server_id:
        raise PanelError(ErrorClass.NOT_FOUND, "Not found")
    return run


def _repeat(
    found: ServerScope,
    header: dict[str, object] | None,
    machine: str | None,
    releases: Sequence[str] = (MACHINE_PIN,),
) -> Repeat | None:
    """The run's command again, when it is a button the person has; ``sure``
    -- on ``prod``, and for a rollback of the machine (DM-218): ``machine``
    is the box's machine now, by its heartbeat."""
    if header is None:
        return None
    verb, given = header.get("verb"), header.get("args")
    if not isinstance(verb, str) or verb not in VERBS or not isinstance(given, dict):
        return None
    args = {str(key): value for key, value in given.items() if key != CONFIRM}
    try:
        VERBS[verb].args.model_validate(args)
    except ValidationError:
        return None
    # changed by DM-293: a tag of self-update -- one of the releases known
    if not_a_button(verb, args, releases) is not None:
        return None
    role = found.server.role
    needed = needed_permission(verb, args, role)
    if needed is not None and needed not in found.scope.permissions:
        return None
    original = {str(key): value for key, value in given.items()}
    return Repeat(
        verb=verb,
        args=args,
        sure=needs_sure(verb, args, role) or rolls_back(verb, args, machine),
        name=destructive(verb, original),
    )


async def gapless(
    session: AsyncSession, run_id: str, after: int
) -> list[tuple[int, object]]:
    rows = await session.execute(
        select(Event.seq, Event.body)
        .where(Event.run_id == run_id, Event.seq > after)
        .order_by(Event.seq)
    )
    lines: list[tuple[int, object]] = []
    expected = after + 1
    for seq, body in rows.all():
        if seq != expected:
            break
        lines.append((seq, body))
        expected += 1
    return lines


@router.get("/servers/{server_id}/runs/{run_id}")
async def run_page(
    run_id: str, found: AboutServer, core: Annotated[Core, Depends(get_core)]
) -> RunPage:
    session = found.scope.session
    run = await _run(session, found.server.id, run_id)
    verdict = await session.get(Verdict, run_id)
    header = await session.scalar(
        select(Event.body).where(Event.run_id == run_id, Event.seq == 1)
    )
    lines = await gapless(session, run_id, 0)
    state = await session.get(ServerState, found.server.id)
    machine = None if state is None else state.machine_version
    body = None if verdict is None else verdict.body

    def holds(verb: str) -> bool:
        return _holds(found, verb)

    return RunPage(
        run_id=run.run_id,
        server_name=found.server.name,
        verb=run.verb,
        actor=run.actor,
        started_at=run.started_at,
        ended_at=run.ended_at,
        outcome=run.outcome,
        status=await _state_of(session, found.server.id, run),
        verdict=None
        if body is None or verdict is None
        else VerdictRef(
            result=str(body.get("result")),
            exit_code=int(str(body.get("exit_code"))),
            finished=str(body.get("finished")),
            verified=verdict.verified,
        ),
        report_llm=None if verdict is None else verdict.report_llm,
        repeat=_repeat(found, header, machine, (await known(core)).tags),
        last_seq=len(lines),
        key_wait=await key_wait(session, run_id),
        started_by=(await started_by(session, [run]))[run.run_id],
        machine_update=await _machine_update(session, run, header, body),
        findings=findings_of(body),
        progress=progress_of(lines),
        can_stop=verdict is None and holds(STOP_RUN),
        can_key_look=verdict is None and holds(KEY_LOOK),
        can_key_check=verdict is not None
        and run.command_id is not None
        and holds(KEY_CHECK),
    )


async def _machine_update(
    session: AsyncSession,
    run: Run,
    header: dict[str, object] | None,
    verdict: dict[str, object] | None,
) -> MachineUpdate | None:
    """A ``self-update``: its tag -- by its verdict, or its journal's header
    while it runs -- and the machine before it (DM-221)."""
    if run.verb != SELF_UPDATE:
        return None
    told = verdict if verdict is not None else header
    args = None if told is None else told.get("args")
    tag = args.get("tag") if isinstance(args, dict) else None
    return MachineUpdate.of(run.run_id, tag, await machine_from(session, run))


def _event(name: str, data: object, seq: int | None = None) -> str:
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    head = f"id: {seq}\n" if seq is not None else ""
    return f"{head}event: {name}\ndata: {text}\n\n"


async def stream_lines(
    sessions: async_sessionmaker[AsyncSession],
    server_id: uuid.UUID,
    run_id: str,
    after: int,
    gone: Callable[[], Coroutine[object, object, bool]],
) -> AsyncIterator[str]:
    """The run's lines after ``after``, as they come (module docstring)."""
    sent = after
    shown: RunStatus | None = None
    told: dict[str, object] | None = None
    unread: set[int] = set()  # notices this stream has logged as unread
    quiet = 0.0
    while True:
        async with sessions() as session:
            run = await _run(session, server_id, run_id)
            lines = await gapless(session, run_id, sent)
            status = await _state_of(session, server_id, run)
            waits = await key_wait(session, run_id, said=unread)
        for seq, body in lines:
            yield _event("line", body, seq)
            sent = seq
        if status != shown:
            yield _event("status", {"status": status.value, "last_seq": sent})
            shown = status
        now = None if waits is None else waits.model_dump()
        if now != told:
            yield _event("key", now)
            told = now
        if status in ENDED and not lines:
            return
        if await gone():
            return
        await asyncio.sleep(POLL_S)
        quiet += POLL_S
        if quiet >= KEEPALIVE_S:
            yield ": keepalive\n\n"
            quiet = 0.0


def _holds(found: ServerScope, verb: str) -> bool:
    """Whether the person has the button of ``verb`` on the server -- one rule
    for the run's page and the card (DM-235)."""
    needed = needed_permission(verb, {}, found.server.role)
    return needed is None or needed in found.scope.permissions


@router.get("/servers/{server_id}/key-wait")
async def server_key_wait(found: AboutServer) -> CardKeyWait | None:
    """The card's: the wait for a key of the server's running run (DM-159).
    Changed by DM-235: with whether the person may press "Check the key" --
    the run runs (no verdict, ``running_run``), so the rule of the run's page
    is the permission alone."""
    session = found.scope.session
    run_id = await running_run(session, found.server.id)
    if run_id is None:
        return None
    wait = await key_wait(session, run_id)
    if wait is None:
        return None
    return CardKeyWait(**wait.model_dump(), can_key_look=_holds(found, KEY_LOOK))


@router.get("/streams/servers/{server_id}/runs/{run_id}")
async def run_stream(
    run_id: str,
    request: Request,
    found: AboutServer,
    core: Annotated[Core, Depends(get_core)],
) -> StreamingResponse:
    await _run(found.scope.session, found.server.id, run_id)
    given = request.headers.get("last-event-id", "")
    after = int(given) if given.isascii() and given.isdigit() else 0
    return StreamingResponse(
        stream_lines(
            core.sessions, found.server.id, run_id, after, request.is_disconnected
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )
