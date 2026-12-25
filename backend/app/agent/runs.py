"""Runs, their events and verdicts as boxes send them (``PRIMER-PANEL-TZ-2``
sections 7--9).

- **Events** are the lines of a run's journal, kept by ``(run_id, seq)``: a
  repeated line changes nothing (the first one stays; a repeat with another
  body is a defect of the box, logged). The answer is the last ``seq`` the
  Panel holds with no gap before it -- the agent goes on from the next. The
  header line (``seq`` 1) names the run's verb, actor and start; the line
  ``run_finished`` its end and result.
- **A verdict** is kept once per ``run_id``, its envelope's signature checked
  (``app.agent.signature``): one that does not hold is kept with
  ``verified: false`` -- red in the fleet, never silent. A verdict with no run
  yet (``history``, a run of the console) makes its run.
- **A run is its box's**: a ``run_id`` the Panel holds for another server is
  ``run-foreign`` to this one (contract 4 of v0.1.10; ``box-unknown`` before).
- **A run and its command** (DM-196): the ``command`` of the header line or of
  the verdict, whichever comes first, links them (``app.agent.queue.link``);
  the verdict makes the command ``done``. The signature of the envelope is
  checked over the verdict as the envelope's JSON carries it -- the object
  the box signed (``app.agent.signature``).
- **The project's row first** (DM-406): the verdict of a ``key-check`` that
  runs a run again, and of the ``destroy`` a removal waits for, take the
  project's row before the run's insert (its key on the server): what they do
  after it waits for the project's row, and a reinstall holds the project's
  row while it waits for the server's.
"""

import logging
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime

from pridem.events import Json
from pridem.protocol import EventBatch, VerdictEnvelope
from pridem.state import HeaderLine, RunFinishedLine
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import queue
from app.agent.again import KEY_CHECK, run_again
from app.agent.box import AgentRefusalError
from app.agent.manage import removed_by_verdict
from app.agent.models import Command, Event, Run, Verdict
from app.agent.signature import public_key, verdict_holds
from app.core.errors import ErrorClass, PanelError
from app.projects.models import Project, Server

logger = logging.getLogger(__name__)


def _moment(value: str | datetime) -> str:
    """A moment of contract 2 as its JSON form."""
    if isinstance(value, datetime):
        return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return value


async def _run_of(session: AsyncSession, server_id: uuid.UUID, run_id: str) -> Run:
    """The run, made if new, locked; another server's -- ``run-foreign``."""
    await session.execute(
        insert(Run)
        .values(run_id=run_id, server_id=server_id)
        .on_conflict_do_nothing(index_elements=["run_id"])
    )
    run = await session.scalar(
        select(Run).where(Run.run_id == run_id).with_for_update()
    )
    if run is None or run.server_id != server_id:
        raise AgentRefusalError("run-foreign")
    return run


async def last_seq(session: AsyncSession, run_id: str) -> int:
    """The last ``seq`` held with no gap before it (0 -- none)."""
    held = await session.scalars(
        select(Event.seq).where(Event.run_id == run_id).order_by(Event.seq)
    )
    last = 0
    for seq in held:
        if seq != last + 1:
            break
        last = seq
    return last


async def keep_events(
    session: AsyncSession, server_id: uuid.UUID, run_id: str, batch: EventBatch
) -> int:
    run = await _run_of(session, server_id, run_id)
    for line in batch.events:
        body = line.model_dump(mode="json")
        if isinstance(line, HeaderLine):
            if line.run_id != run_id:
                raise PanelError(ErrorClass.INVALID, "the header names another run")
            run.verb = run.verb or line.verb
            run.actor = run.actor or line.actor.model_dump(mode="json")
            run.started_at = run.started_at or _moment(line.started)
            if line.command is not None:
                await queue.link(session, server_id, run, line.command)
        if isinstance(line, RunFinishedLine):
            run.ended_at = run.ended_at or line.at
            run.outcome = run.outcome or line.result
        kept = await session.scalar(
            insert(Event)
            .values(run_id=run_id, seq=line.seq, at=line.at, body=body)
            .on_conflict_do_nothing(index_elements=["run_id", "seq"])
            .returning(Event.seq)
        )
        if kept is None:
            held = await session.scalar(
                select(Event.body).where(Event.run_id == run_id, Event.seq == line.seq)
            )
            if held != body:
                logger.warning(
                    "a repeated line of a journal differs from the one kept",
                    extra={
                        "event": "agent.event_differs",
                        "ctx": {"run_id": run_id, "seq": line.seq},
                    },
                )
    await session.flush()
    return await last_seq(session, run_id)


async def _project_first(
    session: AsyncSession, server: Server, run_id: str, named: str | None
) -> None:
    """The project's row, locked before the run's insert, for a verdict whose
    work after it takes the project's row (module docstring, DM-406): of a
    ``key-check`` with a run to run again, or of the ``destroy`` the server's
    removal waits for. The command -- the verdict's, else the run's own.
    Under the project's row the box is asked again: one a reinstall let go
    meanwhile is ``box-unknown`` -- its run is not run again on the new box,
    and its destroy removes nothing."""
    command_id: uuid.UUID | None
    try:
        command_id = None if named is None else uuid.UUID(named)
    except ValueError:
        command_id = None
    if command_id is None:
        command_id = await session.scalar(
            select(Run.command_id).where(
                Run.run_id == run_id, Run.server_id == server.id
            )
        )
    if command_id is None:
        return
    if command_id != server.removal_command:
        again = await session.scalar(
            select(Command.id).where(
                Command.id == command_id,
                Command.server_id == server.id,
                Command.verb == KEY_CHECK,
                Command.repeat_run.is_not(None),
            )
        )
        if again is None:
            return
    await session.scalar(
        select(Project.id).where(Project.id == server.project_id).with_for_update()
    )
    box = await session.scalar(select(Server.box_id).where(Server.id == server.id))
    if box is None or box != server.box_id:
        raise AgentRefusalError("box-unknown")


async def keep_verdict(
    session: AsyncSession,
    server: Server,
    run_id: str,
    envelope: VerdictEnvelope,
    signed: Mapping[str, Json],
    superadmin: int | None = None,
) -> str:
    """Keep the envelope; ``signed`` -- its verdict as the envelope's JSON
    carries it. Changed by DM-312: the run's first verdict, green and
    verified, of a ``key-check`` that names a run puts that run's command in
    the queue again (``app.agent.again``; ``superadmin`` -- the Panel's)."""
    verdict = envelope.verdict
    if verdict.run_id != run_id:
        raise PanelError(ErrorClass.INVALID, "the verdict names another run")
    await _project_first(session, server, run_id, verdict.command)
    run = await _run_of(session, server.id, run_id)
    run.verb = run.verb or verdict.verb
    run.actor = run.actor or verdict.actor.model_dump(mode="json")
    run.started_at = run.started_at or _moment(verdict.started)
    run.ended_at = run.ended_at or _moment(verdict.finished)
    run.outcome = run.outcome or verdict.result
    if verdict.command is not None:
        await queue.link(session, server.id, run, verdict.command)
    # a box that sends a verdict is registered: its key is there (DM-241)
    key = server.box_key_public or ""
    verified = bool(key) and verdict_holds(public_key(key), envelope.signature, signed)
    kept = await session.scalar(
        insert(Verdict)
        .values(
            run_id=run_id,
            server_id=server.id,
            body=verdict.model_dump(mode="json"),
            envelope_signature=envelope.signature,
            verified=verified,
            signed_on_send=envelope.signed_on_send,
            report_llm=envelope.report_llm,
        )
        .on_conflict_do_nothing(index_elements=["run_id"])
        .returning(Verdict.run_id)
    )
    await queue.finish(session, run)
    first = kept is not None  # a verdict sent again keeps nothing more
    green = first and verified and verdict.result == "green"
    await run_again(session, server, run, green, superadmin)
    # DM-252: the destroy --all a removal waits for, green and verified --
    # the server goes with its history
    await removed_by_verdict(
        session, server.id, run.command_id, verified and verdict.result == "green"
    )
    if not verified:
        logger.warning(
            "a verdict whose signature does not hold, kept unverified",
            extra={"event": "agent.verdict_unverified", "ctx": {"run_id": run_id}},
        )
    return run_id
