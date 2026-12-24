"""The queue of commands of a server (``PRIMER-PANEL-TZ-2`` section 6).

Giving a command is taking it: the oldest ``queued`` command of the server
becomes ``taken`` in the same short transaction that reads it (``SELECT ...
FOR UPDATE SKIP LOCKED``), and only when the server has no ``taken`` one -- a
partial unique index holds "one ``taken`` per server" even against a race.
The long-poll waits WITHOUT a transaction: it asks again every
``POLL_PAUSE_S`` seconds for up to ``POLL_WINDOW_S`` (under the agent's 60 s
and nginx's 90 s, DM-147), then answers 204.

Changed by DM-312: ``stop-run`` is the one command given while the server
has a ``taken`` one -- the agent asks for it with its loop of the stop while
a run holds the box (the machine's DM-309), and nothing else then; the index
leaves it out. It ends by the agent's ``stopped`` (``done``) or a refusal.
Changed by DM-377: ``key-look`` -- "Check the key" of the run that waits for
one -- is the other (``TO_A_RUN``); it ends by the agent's ``key-asked``.

Commands do not repeat themselves: a ``taken`` one is ``expired`` once
``EXPIRE_AFTER`` has passed since it was taken -- lazily, wherever the
server's commands are read (the box's next poll, the list of a person, a new
command), no process in the background.

A command and its run (DM-138, changed by DM-196): the box runs a command as
``pridem --json --command <id> <verb>``, and the id comes back in the run's
journal header and in its verdict. Whichever comes first links the two
(``link``): ``commands.run_id`` and ``runs.command_id``. A ``taken`` command
with its run is running; its verdict makes it ``done`` (``finish``) -- the
result of the run is the verdict's own. A command the Panel does not have is
not linked (a run of the console, another Panel): the run is kept, a line
logged. A command of another server is ``run-foreign``.

Expiry, lazily, wherever the server's commands are read:

- a ``taken`` command no run took up, ``EXPIRE_AFTER`` after it was taken;
- a ``taken`` command whose run died: the box says its journal is left
  without a verdict and nobody holds the lock (``app.runs.status.dead``, the
  rule of an ``abandoned`` run). Only the box's own fields tell it: while
  another command holds the lock, a dead run and a running one look the same,
  and the command waits -- until the lock is free, or until the next command
  under the lock gives the dead run its verdict (``recover``).

A verdict that comes after an expiry still makes the command ``done``: the
fact wins.

Changed by DM-394 (the owner's word 24.12): one ``update`` of a server at a
time, whichever way it comes -- "Apply", a button, an AI assistant, the run
again after its key, an automatic update. One question, ``going_update``,
asked under the server's row (``hold_server``); the way it came decides what
an update going without a command of the Panel (a run of the console) does:
a person's way is refused, an automatic one queues as before (the box
refuses it busy, ``app.agent.autoupdate.busy_round`` leads it -- DM-325).
"""

import asyncio
import logging
import uuid
from datetime import timedelta

from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent.box import AgentRefusalError
from app.agent.models import Command, CommandState, Run, ServerState
from app.projects.models import Server
from app.runs.status import dead

logger = logging.getLogger(__name__)

STOP_RUN = "stop-run"
KEY_LOOK = "key-look"
TO_A_RUN = frozenset({STOP_RUN, KEY_LOOK})
"""The commands of a run that holds the box: given beside it."""

EXPIRE_AFTER = timedelta(minutes=10)
POLL_WINDOW_S = 55.0
POLL_PAUSE_S = 1.0

UPDATE = "update"
ALREADY_RUNNING = "already running: the server is applying its passport"


class Running(BaseModel):
    """DM-326: the update of the server going -- its command, its run once
    the box took it; no command -- a run the box began by itself (the
    console). Moved here by DM-394 from ``app.passports.changes``."""

    command_id: uuid.UUID | None
    run_id: str | None


async def hold_server(session: AsyncSession, server_id: uuid.UUID) -> None:
    """DM-394: the server's row, ``FOR NO KEY UPDATE`` -- the one place every
    way of an ``update`` passes one at a time. Not ``FOR UPDATE``: a row
    inserted under a key of ``servers`` (a run, a secret of the passport)
    holds ``KEY SHARE`` on it, which ``FOR UPDATE`` waits for -- a verdict
    holding its new run's and an automatic update holding its secret's would
    wait for each other; ``FOR NO KEY UPDATE`` waits for itself alone."""
    await session.scalar(
        select(Server.id).where(Server.id == server_id).with_for_update(key_share=True)
    )


async def going_update(session: AsyncSession, server_id: uuid.UUID) -> Running | None:
    """DM-394: the ``update`` of the server going -- queued; taken and not
    expired (no run yet and taken within ``EXPIRE_AFTER``, or its run not
    dead); or a run of ``update`` open on the box with no command of the
    Panel. The rule of ``expire_taken``, read alone -- nothing written; the
    box's fields read anew (a row read before a lock is not the one now)."""
    state = await session.get(ServerState, server_id, populate_existing=True)
    journals = list(state.journals_without_verdict) if state is not None else []
    open_runs = list(state.lock_open_by) if state is not None else []
    rows = await session.execute(
        select(Command.id, Command.state, Command.run_id, Command.taken_at)
        .where(
            Command.server_id == server_id,
            Command.verb == UPDATE,
            Command.state.in_([CommandState.QUEUED.value, CommandState.TAKEN.value]),
        )
        .order_by(Command.requested_at, Command.id)
    )
    fresh = await session.scalar(select(func.now() - EXPIRE_AFTER))
    for command_id, command_state, run_id, taken_at in rows.all():
        if command_state == CommandState.QUEUED.value:
            return Running(command_id=command_id, run_id=None)
        if run_id is None:
            if taken_at is not None and fresh is not None and taken_at >= fresh:
                return Running(command_id=command_id, run_id=None)
        elif not dead(run_id, journals, open_runs):
            return Running(command_id=command_id, run_id=run_id)
    if open_runs:
        run_id = await session.scalar(
            select(Run.run_id)
            .where(
                Run.server_id == server_id,
                Run.run_id.in_(sorted(open_runs)),
                Run.verb == UPDATE,
            )
            .limit(1)
        )
        if run_id is not None:
            return Running(command_id=None, run_id=run_id)
    return None


def going_of(
    origin: str, server_id: uuid.UUID, going: Running
) -> dict[str, str | None]:
    """FIX DM-344: what a refused update says of the one that goes -- its
    command's ``id`` (null: a run the box began with no command of the
    Panel's) and its page: the command's, one address from the queue to the
    verdict (as the auto-update's, DM-325), or the run's. Moved here by
    DM-394 from ``app.ops.router``."""
    if going.command_id is not None:
        page = f"{origin}/servers/{server_id}/commands/{going.command_id}"
        return {"id": str(going.command_id), "run_url": page}
    return {"id": None, "run_url": f"{origin}/servers/{server_id}/runs/{going.run_id}"}


async def expire_taken(session: AsyncSession, server_id: uuid.UUID) -> None:
    """The server's ``taken`` commands that will not end: expired (module
    docstring)."""
    await session.execute(
        update(Command)
        .where(
            Command.server_id == server_id,
            Command.state == CommandState.TAKEN.value,
            Command.run_id.is_(None),
            Command.taken_at < func.now() - EXPIRE_AFTER,
        )
        .values(state=CommandState.EXPIRED.value)
    )
    state = await session.get(ServerState, server_id)
    if state is None:
        return
    running = await session.execute(
        select(Command.id, Command.run_id).where(
            Command.server_id == server_id,
            Command.state == CommandState.TAKEN.value,
            Command.run_id.is_not(None),
        )
    )
    gone = [
        command_id
        for command_id, run_id in running.all()
        if run_id is not None
        and dead(run_id, state.journals_without_verdict, state.lock_open_by)
    ]
    if gone:
        # a guarded write: a verdict that made one done meanwhile stays done
        await session.execute(
            update(Command)
            .where(Command.id.in_(gone), Command.state == CommandState.TAKEN.value)
            .values(state=CommandState.EXPIRED.value)
        )


async def link(
    session: AsyncSession, server_id: uuid.UUID, run: Run, command_id: str
) -> None:
    """Link a run to the command it names (module docstring); the run's row
    is locked by the caller, the command's is locked here -- the run first."""
    try:
        key = uuid.UUID(command_id)
    except ValueError:
        key = None
    command = (
        None
        if key is None
        else await session.scalar(
            select(Command).where(Command.id == key).with_for_update()
        )
    )
    if command is None:
        logger.warning(
            "a run names a command the Panel does not have",
            extra={
                "event": "agent.command_unknown",
                "ctx": {"run_id": run.run_id, "command": command_id},
            },
        )
        return
    if command.server_id != server_id:
        raise AgentRefusalError("run-foreign")
    if command.run_id is None:
        command.run_id = run.run_id
    if run.command_id is None and command.run_id == run.run_id:
        run.command_id = command.id


async def finish(session: AsyncSession, run: Run) -> None:
    """The run's verdict came: its command is done (module docstring)."""
    if run.command_id is None:
        return
    command = await session.scalar(
        select(Command).where(Command.id == run.command_id).with_for_update()
    )
    if command is not None and command.run_id == run.run_id:
        command.state = CommandState.DONE.value


async def take_next(session: AsyncSession, server_id: uuid.UUID) -> Command | None:
    """Take the server's oldest queued command, in the caller's transaction;
    ``None`` -- nothing to give, or a command of the server is taken and no
    command for its run is queued (DM-312, DM-377)."""
    await expire_taken(session, server_id)
    busy = await session.scalar(
        select(Command.id).where(
            Command.server_id == server_id,
            Command.state == CommandState.TAKEN.value,
            Command.verb.not_in(TO_A_RUN),
        )
    )
    queued = select(Command).where(
        Command.server_id == server_id, Command.state == CommandState.QUEUED.value
    )
    if busy is not None:  # DM-312: a run holds the box -- what is for it alone
        queued = queued.where(Command.verb.in_(TO_A_RUN))
    command = await session.scalar(
        queued.order_by(Command.requested_at, Command.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if command is None:
        return None
    command.state = CommandState.TAKEN.value
    command.taken_at = await session.scalar(select(func.now()))
    await session.flush()
    return command


async def wait_for_command(
    sessions: async_sessionmaker[AsyncSession], server_id: uuid.UUID
) -> Command | None:
    """The long-poll: ask every ``POLL_PAUSE_S`` until a command is taken or
    ``POLL_WINDOW_S`` passes. Each ask is its own short transaction."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + POLL_WINDOW_S
    while True:
        try:
            async with sessions() as session, session.begin():
                command = await take_next(session, server_id)
        except IntegrityError:
            # another ask of the same server took one first: the index of
            # "one taken per server" refused this one -- nothing to give
            logger.info(
                "a poll of the server lost the race for a command",
                extra={
                    "event": "agent.take_raced",
                    "ctx": {"server_id": str(server_id)},
                },
            )
            command = None
        if command is not None:
            return command
        if loop.time() + POLL_PAUSE_S > deadline:
            return None
        await asyncio.sleep(POLL_PAUSE_S)
