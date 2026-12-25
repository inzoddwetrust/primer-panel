"""``GET /api/v1/servers``: the fleet (DM-154).

The servers of the projects a person sees (the superadmin, every project;
anybody else, the projects of an active membership -- product and service
alike), not detached; each with the facts its box sent and the reasons it is
red (``app.fleet.reasons``), in the order of the fleet: the page shows them as
they come. A field with no data is ``null`` -- never a made-up value.

The last full ``box-state.v1`` is read by contract 4's own model
(``BoxSnapshot``); one that does not read is no data, logged.
"""

import logging
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pridem.report.box_snapshot import BoxSnapshot, Memory, Space, StackPart, Unmeasured
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import TIMESTAMP, cast, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.actor import Actor
from app.access.models import Membership
from app.access.rules import AnyActor, ServerRead, ServerScope
from app.agent.connect import panel_own
from app.agent.models import Command, Run, ServerState, Verdict
from app.agent.releases import known
from app.agent.tolerant import known_of
from app.core.database import get_db_reader
from app.core.state import Core, get_core
from app.fleet.reasons import (
    PINNED_RELEASE,
    LastVerdict,
    RedReason,
    moment,
    order_key,
    reasons,
    services,
    stacks,
)
from app.ops.passport import checked, switched
from app.passports.models import Passport
from app.projects.models import Project, Server
from app.runs.who import SELF_UPDATE, MachineUpdate

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1")


class ProjectRef(BaseModel):
    id: uuid.UUID
    slug: str
    name: str
    kind: str


class VerdictRef(BaseModel):
    run_id: str
    verb: str
    result: str
    finished: str
    verified: bool


class ServiceRef(BaseModel):
    service: str
    state: str
    health: str


class EntryRef(BaseModel):
    """An entry of a stack (DM-229): the machine starts, stops and restarts
    by the entry (``stack`` of its verbs is the entry's name), and keeps the
    volumes of a persistent one through ``reinstall`` and ``destroy``.
    ``services`` -- None: unmeasured."""

    entry: str
    persistent: bool
    services: list[ServiceRef] | None
    # DM-238: the entry has a database (its app names DATABASE_URL); None --
    # unmeasured, or a machine that does not say it
    database: bool | None = None
    # DM-238: its one-shot jobs and when each last ended well; None -- as above
    jobs: list[dict[str, object]] | None = None


class StackRef(BaseModel):
    stack: str
    release: str | None
    # DM-221: the containers of every entry of the stack; None -- unmeasured
    services: list[ServiceRef] | None = None
    # DM-229: its entries, each with its own containers; None -- unmeasured
    entries: list[EntryRef] | None = None
    # DM-338 (protocol 1.19): what the stack's /health warns of, as the box
    # says it of its entries -- None: not known; ``warnings_read`` -- the box
    # says them at all (a machine before v0.1.30 does not)
    warnings: list[str] | None = Field(default=None, exclude_if=lambda v: v is None)
    warnings_read: bool = Field(default=False, exclude_if=lambda v: not v)


class DiskRef(BaseModel):
    path: str
    total_bytes: int
    free_bytes: int


class MemoryRef(BaseModel):
    total_bytes: int
    available_bytes: int


class ResourcesRef(BaseModel):
    """The box's own measure (DM-221): every disk it measured, its memory --
    ``None`` where it measured nothing."""

    disk: list[DiskRef]
    memory: MemoryRef | None


class Health(BaseModel):
    healthy: int
    unhealthy: int
    starting: int
    none: int


class SslRef(BaseModel):
    mode: str
    expires: str
    renews_from: str | None


class OldCopy(BaseModel):
    """The box took a copy of its passport (``fetch_passport``: ``source:
    copy``) older than the one the Panel holds -- and why (its ``panel``)."""

    running: int
    newest: int
    why: str | None


class Removal(BaseModel):
    command: uuid.UUID
    state: str
    run_id: str | None
    result: str | None


class Stale(BaseModel):
    until: str
    verb: str


class FleetServer(BaseModel):
    id: uuid.UUID
    name: str
    role: str
    # DM-241: False -- the server waits for its box (its passport is in the
    # Panel, the box has not registered yet)
    connected: bool = True
    project: ProjectRef
    heartbeat_at: datetime | None
    machine_version: str | None
    # DM-310: the address the agent last came from; None -- never came
    ip: str | None = None
    machine_release: str
    verdict: VerdictRef | None
    stacks: list[StackRef] | None
    health: Health | None
    ssl: SslRef | None
    measured_at: str | None
    resources: ResourcesRef | None = None  # DM-221
    # DM-221: the last green verified machine update -- "X -> Y"
    machine_update: MachineUpdate | None = None
    # DM-246 (B4): the server runs on an older copy of its passport -- the
    # version it took, the one the Panel holds, why it took no newer
    old_copy: OldCopy | None = None
    # DM-252: the destroy --all the server's removal waits for -- the command,
    # its state, and its run's result once it ended (red: the server stays)
    removal: Removal | None = None
    # DM-238: the server's components as the machine says them (machine,
    # product, brand by slot, services -- TZ of the machine 0.7.47 Q) and the
    # parts of the machine -- its own form, as it comes (an unmeasured part
    # is ``{"unmeasured": code}``); None -- a machine that does not say them
    components: dict[str, object] | None = None
    machine_parts: list[dict[str, object]] | dict[str, object] | None = None
    reasons: list[RedReason]
    # DM-323 (one truth after "up"): the newest green verified run that changes
    # what runs ended after the box last measured itself -- until it sends
    # fresh data its components are "updating", not the versions it measured
    stale: Stale | None = None
    # DM-323: the checks of the machine the passport turns off -- the card's
    # alone (None in the fleet's list)
    checks_off: list[str] | None = None
    # DM-406: the Panel's own server -- reinstalled with its product standing
    # alone (the Panel runs on it); the card's of a server with a passport
    # alone (None in the list)
    panel: bool | None = None


def _snapshot(
    server_id: uuid.UUID, raw: dict[str, object] | None
) -> BoxSnapshot | None:
    if raw is None:
        return None
    try:
        # changed by DM-326: an older box's snapshot read as the pin reads it
        return known_of(BoxSnapshot, raw)
    except ValidationError:
        logger.warning(
            "a full state of a box that does not read",
            extra={
                "event": "fleet.snapshot_unread",
                "ctx": {"server_id": str(server_id)},
            },
        )
        return None


def _health(snapshot: BoxSnapshot | None) -> Health | None:
    found = services(snapshot)
    if found is None:
        return None
    return Health(
        healthy=found.count("healthy"),
        unhealthy=found.count("unhealthy"),
        starting=found.count("starting"),
        none=found.count("none"),
    )


def _ssl(server_id: uuid.UUID, snapshot: BoxSnapshot | None) -> SslRef | None:
    """The certificate as the page shows it; an end that is no date -- no
    data, logged (DM-210): the page shows a person no text of the box's that
    the Panel could not read. A start of renewal that is none -- the end
    alone."""
    if snapshot is None or isinstance(snapshot.ssl, Unmeasured):
        return None
    ssl = snapshot.ssl
    renews = ssl.renews_from if isinstance(ssl.renews_from, str) else None
    unread = [
        name
        for name, value in (("expires", ssl.expires), ("renews_from", renews))
        if value is not None and moment(value) is None
    ]
    if unread:
        logger.warning(
            "a moment of a certificate that is no date",
            extra={
                "event": "fleet.ssl_moment_unread",
                "ctx": {"server_id": str(server_id), "fields": unread},
            },
        )
    if "expires" in unread:
        return None
    if "renews_from" in unread:
        renews = None
    return SslRef(mode=ssl.mode, expires=ssl.expires, renews_from=renews)


async def _newest(core: Core) -> str:
    """The newest release of the machine known (DM-293: from GitHub)."""
    return (await known(core)).newest.removeprefix("v")


@router.get("/servers")
async def fleet(
    actor: Annotated[Actor, Depends(AnyActor())],
    session: Annotated[AsyncSession, Depends(get_db_reader)],
    core: Annotated[Core, Depends(get_core)],
) -> list[FleetServer]:
    query = (
        select(Server, Project, ServerState)
        .join(Project, Project.id == Server.project_id)
        .outerjoin(ServerState, ServerState.server_id == Server.id)
        .where(Server.detached_at.is_(None))
    )
    if not actor.is_superadmin:
        seen = select(Membership.project_id).where(
            Membership.user_id == actor.user_id, Membership.revoked_at.is_(None)
        )
        query = query.where(Server.project_id.in_(seen))
    rows = [(s, p, st) for s, p, st in (await session.execute(query)).all()]
    fleet = await describe(session, rows, await _newest(core))
    fleet.sort(key=lambda each: order_key(each.name, each.reasons))
    return fleet


@router.get("/servers/{server_id}")
async def server_card(
    found: Annotated[ServerScope, Depends(ServerRead())],
    core: Annotated[Core, Depends(get_core)],
) -> FleetServer:
    """The head of a server's card (DM-155): the fleet's row of one server."""
    state = await found.scope.session.get(ServerState, found.server.id)
    [head] = await describe(
        found.scope.session,
        [(found.server, found.scope.project, state)],
        await _newest(core),
    )
    passport = await found.scope.session.scalar(
        select(Passport.text).where(Passport.server_id == found.server.id)
    )
    if passport is not None:
        data = checked(passport.encode()).data
        given = switched(data)
        head.checks_off = sorted(name for name, on in given.items() if on == "off")
        head.panel = panel_own(data, core.settings)
    return head


def _services(part: StackPart) -> list[ServiceRef] | None:
    if not isinstance(part.entries, list):
        return None
    found: list[ServiceRef] = []
    for entry in part.entries:
        if not isinstance(entry.services, list):
            return None
        found += [
            ServiceRef(service=s.service, state=str(s.state), health=str(s.health))
            for s in entry.services
        ]
    return found


def _entries(part: StackPart) -> list[EntryRef] | None:
    if not isinstance(part.entries, list):
        return None
    return [
        EntryRef(
            entry=entry.entry,
            persistent=entry.persistent,
            services=None
            if not isinstance(entry.services, list)
            else [
                ServiceRef(service=s.service, state=str(s.state), health=str(s.health))
                for s in entry.services
            ],
            database=entry.database if isinstance(entry.database, bool) else None,
            jobs=None
            if entry.jobs is None
            else [job.model_dump(mode="json") for job in entry.jobs],
        )
        for entry in part.entries
    ]


def _components(snapshot: BoxSnapshot | None) -> dict[str, object] | None:
    if snapshot is None or snapshot.components is None:
        return None
    dumped: dict[str, object] = snapshot.components.model_dump(mode="json")
    return dumped


def _machine_parts(
    snapshot: BoxSnapshot | None,
) -> list[dict[str, object]] | dict[str, object] | None:
    if snapshot is None or snapshot.machine_parts is None:
        return None
    if isinstance(snapshot.machine_parts, Unmeasured):
        unmeasured: dict[str, object] = snapshot.machine_parts.model_dump(mode="json")
        return unmeasured
    return [part.model_dump(mode="json") for part in snapshot.machine_parts]


def _resources(snapshot: BoxSnapshot | None) -> ResourcesRef | None:
    if snapshot is None:
        return None
    found = snapshot.resources
    disks = [
        DiskRef(
            path=disk.path,
            total_bytes=disk.space.total_bytes,
            free_bytes=disk.space.free_bytes,
        )
        for disk in found.disk
        if isinstance(disk.space, Space)
    ]
    memory = (
        MemoryRef(
            total_bytes=found.memory.total_bytes,
            available_bytes=found.memory.available_bytes,
        )
        if isinstance(found.memory, Memory)
        else None
    )
    return ResourcesRef(disk=disks, memory=memory)


async def _removals(
    session: AsyncSession, servers: list[Server]
) -> dict[uuid.UUID, Removal]:
    """The removal each server waits for (DM-252)."""
    waiting = {s.removal_command: s.id for s in servers if s.removal_command}
    if not waiting:
        return {}
    found: dict[uuid.UUID, Removal] = {}
    rows = await session.execute(
        select(Command.id, Command.state, Command.run_id, Verdict.body["result"].astext)
        .outerjoin(Verdict, Verdict.run_id == Command.run_id)
        .where(Command.id.in_(list(waiting)))
    )
    for command, state, run_id, result in rows.all():
        found[waiting[command]] = Removal(
            command=command, state=state, run_id=run_id, result=result
        )
    return found


async def _old_copies(
    session: AsyncSession, ids: list[uuid.UUID]
) -> dict[uuid.UUID, OldCopy]:
    """The newest verified verdict of each server that read its passport, and
    the version the Panel holds: an old copy when it took one below it."""
    finished = cast(Verdict.body["finished"].astext, TIMESTAMP(timezone=True))
    rows = await session.execute(
        select(Verdict.server_id, Verdict.body["steps"], Passport.version)
        .join(Passport, Passport.server_id == Verdict.server_id)
        .where(
            Verdict.server_id.in_(ids),
            Verdict.verified.is_(True),
            Verdict.body.contains({"steps": [{"name": "fetch_passport"}]}),
        )
        .ext(distinct_on(Verdict.server_id))
        .order_by(Verdict.server_id, finished.desc(), Verdict.run_id.desc())
    )
    found: dict[uuid.UUID, OldCopy] = {}
    for server_id, steps, newest in rows.all():
        for step in steps if isinstance(steps, list) else []:
            if not isinstance(step, dict) or step.get("name") != "fetch_passport":
                continue
            fact = step.get("verify")
            if not isinstance(fact, dict) or fact.get("source") != "copy":
                continue
            running = fact.get("version")
            if isinstance(running, int) and running < newest:
                why = fact.get("panel")
                found[server_id] = OldCopy(
                    running=running,
                    newest=newest,
                    why=why if isinstance(why, str) else None,
                )
    return found


async def _machine_updates(
    session: AsyncSession, ids: list[uuid.UUID]
) -> dict[uuid.UUID, MachineUpdate]:
    """The last green verified ``self-update`` of each server (DM-221)."""
    finished = cast(Verdict.body["finished"].astext, TIMESTAMP(timezone=True))
    rows = await session.execute(
        select(
            Verdict.server_id,
            Verdict.run_id,
            Verdict.body["args"],
            Command.machine_from,
        )
        .join(Run, Run.run_id == Verdict.run_id)
        .outerjoin(Command, Command.id == Run.command_id)
        .where(
            Verdict.server_id.in_(ids),
            Verdict.verified.is_(True),
            Verdict.body["verb"].astext == SELF_UPDATE,
            Verdict.body["result"].astext == "green",
        )
        .ext(distinct_on(Verdict.server_id))
        .order_by(Verdict.server_id, finished.desc(), Verdict.run_id.desc())
    )
    return {
        server_id: MachineUpdate.of(
            run_id, args.get("tag") if isinstance(args, dict) else None, before
        )
        for server_id, run_id, args, before in rows.all()
    }


STALE_VERBS = ("self-update", "update", "deploy", "install", "rollback", "reinstall")
"""The verbs whose green run changes what runs on the box (DM-323)."""


def _moment(text: str | None) -> datetime | None:
    if text is None:
        return None
    try:
        found = datetime.fromisoformat(text)
    except ValueError:
        return None
    return found if found.tzinfo is not None else found.replace(tzinfo=UTC)


async def _changing(
    session: AsyncSession, ids: list[uuid.UUID]
) -> dict[uuid.UUID, Stale]:
    """The newest green verified run of each server that changes what runs."""
    finished = cast(Verdict.body["finished"].astext, TIMESTAMP(timezone=True))
    rows = await session.execute(
        select(
            Verdict.server_id,
            Verdict.body["finished"].astext,
            Verdict.body["verb"].astext,
        )
        .where(
            Verdict.server_id.in_(ids),
            Verdict.verified.is_(True),
            Verdict.body["result"].astext == "green",
            Verdict.body["verb"].astext.in_(STALE_VERBS),
        )
        .ext(distinct_on(Verdict.server_id))
        .order_by(Verdict.server_id, finished.desc(), Verdict.run_id.desc())
    )
    return {
        server_id: Stale(until=ended, verb=verb)
        for server_id, ended, verb in rows.all()
        if isinstance(ended, str) and isinstance(verb, str)
    }


def warnings_of(raw: dict[str, object] | None, stack: str) -> dict[str, object]:
    """DM-338: a stack's ``warnings`` as its card says them, from the box's
    snapshot as kept -- the machine (v0.1.30) gives each entry with an app
    its ``warnings``: ``null`` -- not measured. The stack's: the lines of its
    entries, each once, in their order; one entry not measured -- not known
    (None). No entry says them (a machine before v0.1.30) -- nothing read."""
    found = (raw or {}).get("stacks")
    for part in found if isinstance(found, list) else []:
        if not isinstance(part, dict) or part.get("stack") != stack:
            continue
        entries = part.get("entries")
        said = [
            entry["warnings"]
            for entry in (entries if isinstance(entries, list) else [])
            if isinstance(entry, dict) and "warnings" in entry
        ]
        if not said:
            return {}
        if any(not isinstance(lines, list) for lines in said):
            return {"warnings": None, "warnings_read": True}
        lines = [line for one in said for line in one if isinstance(line, str)]
        return {"warnings": list(dict.fromkeys(lines)), "warnings_read": True}
    return {}


def stale_of(changed: Stale | None, measured_at: str | None) -> Stale | None:
    """``changed`` when it ended after the box's measure (none -- not
    measured yet: stale too); else ``None``."""
    if changed is None:
        return None
    ended, measured = _moment(changed.until), _moment(measured_at)
    if ended is None:
        return None
    return changed if measured is None or ended > measured else None


async def describe(
    session: AsyncSession,
    rows: Sequence[tuple[Server, Project, ServerState | None]],
    newest: str = PINNED_RELEASE,
) -> list[FleetServer]:
    """Every server of ``rows`` as the fleet shows it (changed by DM-155: one
    builder for the fleet and a server's card)."""
    ids = [server.id for server, _, _ in rows]
    finished = cast(Verdict.body["finished"].astext, TIMESTAMP(timezone=True))
    last = await session.execute(
        select(
            Verdict.server_id,
            Verdict.run_id,
            Verdict.body["verb"].astext,
            Verdict.body["result"].astext,
            Verdict.body["finished"].astext,
            Verdict.verified,
        )
        .where(Verdict.server_id.in_(ids))
        .ext(distinct_on(Verdict.server_id))
        .order_by(Verdict.server_id, finished.desc(), Verdict.run_id.desc())
    )
    verdicts = {
        server_id: VerdictRef(
            run_id=run_id, verb=verb, result=result, finished=ended, verified=verified
        )
        for server_id, run_id, verb, result, ended, verified in last.all()
    }
    updates = await _machine_updates(session, ids)
    copies = await _old_copies(session, ids)
    removals = await _removals(session, [s for s, _, _ in rows])
    changing = await _changing(session, ids)
    now = datetime.now(UTC)
    fleet: list[FleetServer] = []
    for server, project, state in rows:
        snapshot = _snapshot(server.id, None if state is None else state.snapshot)
        verdict = verdicts.get(server.id)
        found = reasons(
            connected=server.box_id is not None,
            heartbeat_at=None if state is None else state.last_heartbeat_at,
            machine_version=None if state is None else state.machine_version,
            verdict=None
            if verdict is None
            else LastVerdict(verdict.result, verdict.verified),
            snapshot=snapshot,
            now=now,
            newest=newest,
        )
        parts = stacks(snapshot)
        fleet.append(
            FleetServer(
                id=server.id,
                name=server.name,
                role=server.role,
                connected=server.box_id is not None,
                project=ProjectRef(
                    id=project.id,
                    slug=project.slug,
                    name=project.name,
                    kind=project.kind,
                ),
                heartbeat_at=None if state is None else state.last_heartbeat_at,
                machine_version=None if state is None else state.machine_version,
                ip=None if state is None else state.ip,
                # changed by DM-293: the newest release known from GitHub
                machine_release=newest,
                verdict=verdict,
                stacks=None
                if parts is None
                else [
                    StackRef(
                        stack=part.stack,
                        release=part.release if isinstance(part.release, str) else None,
                        services=_services(part),
                        entries=_entries(part),
                        **warnings_of(
                            None if state is None else state.snapshot, part.stack
                        ),
                    )
                    for part in parts
                ],
                resources=_resources(snapshot),
                components=_components(snapshot),
                machine_parts=_machine_parts(snapshot),
                machine_update=updates.get(server.id),
                old_copy=copies.get(server.id),
                removal=removals.get(server.id),
                health=_health(snapshot),
                ssl=_ssl(server.id, snapshot),
                measured_at=None if snapshot is None else snapshot.measured_at,
                reasons=found,
                stale=stale_of(
                    changing.get(server.id),
                    None if snapshot is None else snapshot.measured_at,
                ),
            )
        )
    return fleet
