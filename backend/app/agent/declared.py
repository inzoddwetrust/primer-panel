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
"""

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


class DeclaredOut(BaseModel):
    ref: str
    state: State
    fact: Fact | None = None
    run_id: str | None = None


class AskIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ref: str = Field(pattern=REF, max_length=200)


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


async def _pending(session: AsyncSession, server_id: uuid.UUID, ref: str) -> bool:
    found = await session.scalar(
        select(Command.id)
        .where(
            Command.server_id == server_id,
            Command.verb == DECLARED,
            Command.state.in_([CommandState.QUEUED.value, CommandState.TAKEN.value]),
            Command.args["ref"].astext == ref,
        )
        .limit(1)
    )
    return found is not None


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
    if await _pending(session, found.server.id, ref):
        return DeclaredOut(ref=ref, state="reading")
    return DeclaredOut(ref=ref, state="absent")


@router.post("")
async def ask_declared(body: AskIn, found: Asking) -> DeclaredOut:
    """The fact for ``ref``, or ``declared`` queued for it -- once (module
    docstring)."""
    session, server = found.scope.session, found.server
    locked = select(Server.id).where(Server.id == server.id).with_for_update()
    await session.scalar(locked)
    held = await last(session, server.id, body.ref)
    if held is not None:
        return DeclaredOut(ref=body.ref, state="read", fact=held[0], run_id=held[1])
    if await _pending(session, server.id, body.ref):
        return DeclaredOut(ref=body.ref, state="reading")
    state = await session.get(ServerState, server.id)
    machine = None if state is None else state.machine_version
    if server.box_id is None or not runs_declared(machine):
        return DeclaredOut(ref=body.ref, state="unavailable")
    command = Command(
        server_id=server.id,
        verb=DECLARED,
        args={"ref": body.ref},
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
    return DeclaredOut(ref=body.ref, state="reading")
