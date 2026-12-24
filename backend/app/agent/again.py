"""The deploy run again once its key works (DM-312; the machine's DM-309, the
owner's word 14.12, the dispatcher's bet he took: "the Panel runs the deploy
again after a green ``key-check``").

The machine waits for no key any more: a step with no access is red at once
(``no-access``), its public key in a notice ``key_needed``. A person adds the
key and presses "I added the key": ``key-check`` goes to the queue naming that
run (``commands.repeat_run``). Its first verdict, green and verified, puts the
verb and the arguments of the run's own command in the queue again, asked by
the same person -- when:

- the command of that run is known (a run of the console has none to repeat);
- it needs the very permission ``key-check`` needed on the server's role --
  the person showed it pressing the button -- and the person holds it still
  (a membership not revoked, or the superadmin). A destructive command never
  does: each needs a permission of its own (``destructive``, ``db``,
  ``seeds``, ``project_verbs``), and a person confirms it -- the page offers
  "Repeat".

Nothing else: a red ``key-check`` puts nothing in the queue; its fact says
which repository still refuses.

Changed by DM-394: an ``update`` again while an update of the server goes
(the queue's one question, ``going_update``, under the server's row; a run
of the console too) -- nothing queued, a line in the Panel's log. The
project's row is taken before the server's, as every writer of a server
takes it: a person's way holds the project's and waits for the server's;
the audit of the run again inserted under the server's would wait for the
project's -- each for the other.
"""

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.models import Membership, User
from app.access.permissions import effective
from app.agent.models import Command, CommandState, Run
from app.agent.queue import UPDATE, going_update, hold_server
from app.agent.verbs import needed_permission
from app.audit.models import ActorKind
from app.audit.service import record
from app.projects.models import Project, Server

logger = logging.getLogger(__name__)

KEY_CHECK = "key-check"


async def _holds(
    session: AsyncSession,
    server: Server,
    user_id: uuid.UUID,
    needed: object,
    superadmin: int | None,
) -> bool:
    user = await session.get(User, user_id)
    if user is None or user.deactivated_at is not None:
        return False
    if superadmin is not None and user.telegram_id == superadmin:
        return True
    membership = await session.scalar(
        select(Membership).where(
            Membership.project_id == server.project_id,
            Membership.user_id == user_id,
            Membership.revoked_at.is_(None),
        )
    )
    if membership is None:
        return False
    held = effective(
        membership.permissions, is_admin=membership.is_admin, is_superadmin=False
    )
    return needed is None or needed in held


async def run_again(
    session: AsyncSession,
    server: Server,
    run: Run,
    green: bool,
    superadmin: int | None,
) -> Command | None:
    """The run ``key-check`` named, queued again (the module); ``None`` --
    nothing queued. ``green`` -- the run's first verdict, green and verified."""
    if not green or run.command_id is None:
        return None
    check = await session.get(Command, run.command_id)
    if check is None or check.verb != KEY_CHECK or check.repeat_run is None:
        return None
    earlier = await session.get(Run, check.repeat_run)
    first = (
        None
        if earlier is None or earlier.command_id is None
        else await session.get(Command, earlier.command_id)
    )
    if first is None or first.server_id != server.id:
        logger.info(
            "a key-check names no command of the server to run again",
            extra={"event": "agent.again_none", "ctx": {"run_id": check.repeat_run}},
        )
        return None
    needed = needed_permission(first.verb, first.args, server.role)
    if needed != needed_permission(KEY_CHECK, {}, server.role):
        return None
    if not await _holds(session, server, check.requested_by, needed, superadmin):
        return None
    if first.verb == UPDATE:
        await session.scalar(
            select(Project.id).where(Project.id == server.project_id).with_for_update()
        )
        await hold_server(session, server.id)
        going = await going_update(session, server.id)
        if going is not None:
            logger.info(
                "an update goes: the run of the key is not run again",
                extra={
                    "event": "agent.again_going",
                    "ctx": {
                        "server_id": str(server.id),
                        "run_id": check.repeat_run,
                        "going": str(going.command_id or going.run_id),
                    },
                },
            )
            return None
    again = Command(
        server_id=server.id,
        verb=first.verb,
        args=first.args,
        requested_by=check.requested_by,
        state=CommandState.QUEUED.value,
    )
    session.add(again)
    await session.flush()
    record(
        session,
        actor_kind=ActorKind.USER,
        actor_id=check.requested_by,
        project_id=server.project_id,
        action="command.queue",
        object_kind="command",
        object_id=str(again.id),
        details={
            "server_id": str(server.id),
            "verb": first.verb,
            "again_after": str(check.id),
        },
    )
    return again
