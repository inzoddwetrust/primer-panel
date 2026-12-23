"""What a version of the product declares (DM-323): its fields and its
commands, read by the machine's ``declared [<ref>]`` (the machine's DM-324).

- **The fact** is the ``verify`` of the step ``declared`` of a green verified
  verdict of the verb ``declared``, read by the machine's model
  (``declared.v1``): ``{ref, commit, domains: [{name, stack, when}], options:
  [{name, required}], asked: [{stack, key, when}], params: [{stack, key,
  when}], verbs: [{stack, name, args, roles, destructive}]}``. The Panel
  keeps no table of its own: the newest such fact of the server for the ref
  is the word (``last``).
- **The installed version's** (``GET``, the server's card -- its product
  commands): the ref is the product's release as the box last measured it
  (else its ref); the fact held, ``reading``, or ``absent`` -- nothing is
  queued by a reading.
- **Read on asking** (``POST``, the passport's page as it opens, the card's
  button; a ref does not travel in a path): a fact of the ref -- ``read``; a command
  ``declared`` of the ref queued or taken -- ``reading``; else the Panel
  queues one itself, under the lock of the server's row (two pages opened at
  once queue one), and says ``reading``. A box that cannot run the verb is
  asked nothing -- ``unavailable``: no box yet, or no release of the machine
  with the verb (``FIRST_DECLARED``; ``None`` -- the machine has none out, the
  Panel asks no box).
- **Any member** of the project reads and asks it: it changes nothing on the
  box.
- **A branch is read anew** (DM-380, the owner's word 23.12): the fact of a
  branch grows old with each of its commits. Asked ``fresh`` (the passport's
  page as it opens, the window of an update choosing a branch), the fact of a
  branch held is given as it is and ``declared`` of the branch is queued --
  once: a command of it queued or taken is the one followed (two pages opened
  at once follow one) -- ``again``: the command and ``reading``. The page then
  asks ``follow`` that command, which queues nothing: taken to done by a
  green verdict -- ``again`` ``read``, the fact the new one; a red verdict --
  ``failed``, ``why`` its first failed step's reason; refused, expired or
  canceled -- ``failed``, ``why`` the command's state (and its refusal). A
  ref is a branch (``is_branch``) on a test server alone -- prod and preview
  stand on a tag -- when it is no whole commit and no release
  (``vX.Y.Z``, ``X.Y.Z``); a release and a commit never change: read once.
  While the box runs another command the reading waits in the queue (the
  agent holds commands while the box is locked): ``reading`` the longer.
"""

import re
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from packaging.version import InvalidVersion, Version
from pridem.stacks.declared import Declared
from pridem.steps.declared import REF as MACHINE_REF
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import TIMESTAMP, cast, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.rules import ServerRead, ServerScope, ServerWrite
from app.agent.models import Command, CommandState, ServerState, Verdict
from app.audit.models import ActorKind
from app.audit.service import record
from app.core.errors import ErrorClass, PanelError
from app.projects.models import Server

DECLARED = "declared"
FIRST_DECLARED: str | None = "v0.1.28"
"""The first release of the machine with ``declared`` (DM-324, the pin of
DM-325); ``None`` -- none out: the Panel would queue the verb on no box."""
REF = MACHINE_REF
"""A ref the machine's ``declared`` takes: what the Panel asks, it runs."""

READ_BACK = 10
"""How many green facts of a ref, newest first, are read for one the
machine's model takes (DM-325)."""

router = APIRouter(prefix="/api/v1/servers/{server_id}/declared")

Asking = Annotated[ServerScope, Depends(ServerWrite())]
Reading = Annotated[ServerScope, Depends(ServerRead())]


Fact = Declared
"""The fact, as the pinned machine writes it (``declared.v1``): the Panel reads
it by the machine's own model (DM-325, the pin: the forms brought together)."""


State = Literal["read", "reading", "unavailable", "absent"]

WHOLE_COMMIT = re.compile(r"^[0-9a-f]{40}$")
RELEASE = re.compile(r"^v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
TEST = "test"
NOT_RUN = (
    CommandState.REFUSED.value,
    CommandState.EXPIRED.value,
    CommandState.CANCELED.value,
)


def is_branch(ref: str, role: str) -> bool:
    """DM-380: ``ref`` may move -- a branch of a test server: neither a
    whole commit nor a release. Prod and preview stand on a tag."""
    return (
        role == TEST
        and WHOLE_COMMIT.fullmatch(ref) is None
        and RELEASE.fullmatch(ref) is None
    )


class Again(BaseModel):
    """DM-380: the reading anew of a branch -- its command, how it goes, and
    why it did not (a reason of the machine's form: ``code`` and its
    parameters)."""

    command_id: uuid.UUID | None
    state: Literal["reading", "read", "failed"]
    why: dict[str, object] | None = None


class DeclaredOut(BaseModel):
    ref: str
    state: State
    fact: Fact | None = None
    run_id: str | None = None
    again: Again | None = None


class AskIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ref: str = Field(pattern=REF, max_length=200)
    # DM-380: a branch's fact held -- read it anew (the page opening)
    fresh: bool = False
    # DM-380: the reading anew followed -- nothing queued
    follow: uuid.UUID | None = None


def fact_of(body: dict[str, object]) -> Fact | None:
    """The fact of a verdict of ``declared``, or ``None``."""
    steps = body.get("steps")
    for step in steps if isinstance(steps, list) else []:
        if not isinstance(step, dict) or step.get("name") != DECLARED:
            continue
        if step.get("status") != "ok" or not isinstance(step.get("verify"), dict):
            continue
        verify = step["verify"]
        try:
            return Fact.model_validate(
                {key: verify[key] for key in Fact.model_fields if key in verify}
            )
        except ValidationError:
            return None
    return None


async def last(
    session: AsyncSession, server_id: uuid.UUID, ref: str
) -> tuple[Fact, str] | None:
    """The newest fact of the server for ``ref``, and its run."""
    finished = cast(Verdict.body["finished"].astext, TIMESTAMP(timezone=True))
    rows = await session.execute(
        select(Verdict.run_id, Verdict.body)
        .where(
            Verdict.server_id == server_id,
            Verdict.verified.is_(True),
            Verdict.body["verb"].astext == DECLARED,
            Verdict.body["result"].astext == "green",
            Verdict.body.contains(
                {"steps": [{"name": DECLARED, "verify": {"ref": ref}}]}
            ),
        )
        .order_by(finished.desc(), Verdict.run_id.desc())
        .limit(READ_BACK)
    )
    for run_id, body in rows.all():  # a fact the model refuses is passed over
        found = fact_of(body)  # its ref is ``ref``: the filter's
        if found is not None:
            return found, run_id
    return None


async def _pending(
    session: AsyncSession, server_id: uuid.UUID, ref: str
) -> uuid.UUID | None:
    """The command ``declared`` of ``ref`` queued or taken, if one is."""
    found: uuid.UUID | None = await session.scalar(
        select(Command.id)
        .where(
            Command.server_id == server_id,
            Command.verb == DECLARED,
            Command.state.in_([CommandState.QUEUED.value, CommandState.TAKEN.value]),
            Command.args["ref"].astext == ref,
        )
        .limit(1)
    )
    return found


def _version(text: str | None) -> Version | None:
    if text is None:
        return None
    try:
        return Version(text.removeprefix("v"))
    except InvalidVersion:
        return None


def runs_declared(machine_version: str | None) -> bool:
    """Whether a box of ``machine_version`` runs ``declared``."""
    first, found = _version(FIRST_DECLARED), _version(machine_version)
    return first is not None and found is not None and found >= first


def installed_ref(snapshot: dict[str, object] | None) -> str | None:
    """The product's release the box measured, else its ref; ``None`` --
    no product measured."""
    components = snapshot.get("components") if snapshot else None
    product = components.get("product") if isinstance(components, dict) else None
    if not isinstance(product, dict):
        return None
    for key in ("release", "ref"):
        value = product.get(key)
        if isinstance(value, str) and value:
            return value
    return None


@router.get("")
async def read_installed(found: Reading) -> DeclaredOut | None:
    """The fact of the version installed (module docstring); ``None`` -- the
    box measured no product."""
    session = found.scope.session
    state = await session.get(ServerState, found.server.id)
    ref = installed_ref(None if state is None else state.snapshot)
    if ref is None:
        return None
    held = await last(session, found.server.id, ref)
    if held is not None:
        return DeclaredOut(ref=ref, state="read", fact=held[0], run_id=held[1])
    if await _pending(session, found.server.id, ref) is not None:
        return DeclaredOut(ref=ref, state="reading")
    return DeclaredOut(ref=ref, state="absent")


def _why_red(body: dict[str, object]) -> dict[str, object]:
    """The reason of a verdict that is not green: its first failed step's
    (the machine's form, ``code`` and its parameters), else its result."""
    steps = body.get("steps")
    for step in steps if isinstance(steps, list) else []:
        if isinstance(step, dict) and step.get("status") == "failed":
            reason = step.get("reason")
            if isinstance(reason, dict) and isinstance(reason.get("code"), str):
                return dict(reason)
    return {"code": f"result-{body.get('result')}"}


async def _followed(
    session: AsyncSession, server: Server, ref: str, command_id: uuid.UUID
) -> Again:
    """How the reading anew ``command_id`` went (module docstring)."""
    command = await session.get(Command, command_id)
    if (
        command is None
        or command.server_id != server.id
        or command.verb != DECLARED
        or command.args.get("ref") != ref
    ):
        raise PanelError(ErrorClass.NOT_FOUND, "no reading of this ref here")
    if command.state in NOT_RUN:
        why: dict[str, object] = {"code": f"command-{command.state}"}
        if command.refusal:
            why["refusal"] = command.refusal
        return Again(command_id=command.id, state="failed", why=why)
    verdict = (
        None
        if command.run_id is None
        else await session.scalar(
            select(Verdict.body).where(
                Verdict.run_id == command.run_id, Verdict.verified.is_(True)
            )
        )
    )
    if command.state != CommandState.DONE.value or not isinstance(verdict, dict):
        return Again(command_id=command.id, state="reading")
    if verdict.get("result") == "green" and fact_of(verdict) is not None:
        return Again(command_id=command.id, state="read")
    return Again(command_id=command.id, state="failed", why=_why_red(verdict))


async def _queue(found: ServerScope, ref: str) -> uuid.UUID | None:
    """``declared`` of ``ref`` queued (the caller holds the server's row);
    ``None`` -- the box cannot run it."""
    session, server = found.scope.session, found.server
    state = await session.get(ServerState, server.id)
    machine = None if state is None else state.machine_version
    if server.box_id is None or not runs_declared(machine):
        return None
    command = Command(
        server_id=server.id,
        verb=DECLARED,
        args={"ref": ref},
        requested_by=found.scope.actor.user_id,
        state=CommandState.QUEUED.value,
    )
    session.add(command)
    await session.flush()
    record(
        session,
        actor_kind=ActorKind.USER,
        actor_id=found.scope.actor.user_id,
        project_id=found.scope.project.id,
        action="command.queue",
        object_kind="command",
        object_id=str(command.id),
        details={"server_id": str(server.id), "verb": DECLARED, "confirmed": False},
    )
    return command.id


@router.post("")
async def ask_declared(body: AskIn, found: Asking) -> DeclaredOut:
    """The fact for ``ref``, or ``declared`` queued for it -- once; a branch
    held, read anew when asked ``fresh``; a reading anew ``follow``-ed
    (module docstring)."""
    session, server = found.scope.session, found.server
    locked = select(Server.id).where(Server.id == server.id).with_for_update()
    await session.scalar(locked)
    again: Again | None = None
    if body.follow is not None:
        again = await _followed(session, server, body.ref, body.follow)
    held = await last(session, server.id, body.ref)
    if held is not None:
        if again is None and body.fresh and is_branch(body.ref, server.role):
            command = await _pending(session, server.id, body.ref)
            if command is None:
                command = await _queue(found, body.ref)
            again = (
                Again(command_id=None, state="failed", why={"code": "unavailable"})
                if command is None
                else Again(command_id=command, state="reading")
            )
        return DeclaredOut(
            ref=body.ref, state="read", fact=held[0], run_id=held[1], again=again
        )
    if await _pending(session, server.id, body.ref) is not None:
        return DeclaredOut(ref=body.ref, state="reading", again=again)
    if again is not None:  # followed to its end, and no fact of the ref
        return DeclaredOut(ref=body.ref, state="absent", again=again)
    if await _queue(found, body.ref) is None:
        return DeclaredOut(ref=body.ref, state="unavailable")
    return DeclaredOut(ref=body.ref, state="reading")
