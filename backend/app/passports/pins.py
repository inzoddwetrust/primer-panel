"""A service's version a test server holds in its passport (DM-326, the
Panel's side; the machine v0.1.29, rule 20): ``services.<stack>.version``,
``X.Y.Z``. The service's "↑" on a test server writes it (``app.ops.router``,
the field's edit); the deploy runs it in place of the lock's until the lock
reaches it. Then the machine's green verdict warns -- ``check_lock``'s
``lock-reached``, "the lock reached <service> <version>; the passport's
version is not needed" -- and the Panel takes the field away itself (the
dispatcher's answer 20.12, P.5): a new version of the passport, no apply --
nothing changes on the box, its lock already runs the service.

One round of the Panel's worker (``app.passports.work``) reads every passport
that holds a service's version against its server's newest green and
verified verdict that checked the lock; a version at or below what the lock
reached goes, a higher one -- typed since -- stays. Each server in its own
transaction, the locks in the order of every writer of a passport: the
project's row, then the passport's."""

import logging
import uuid

from sqlalchemy import TIMESTAMP, cast, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.models import Verdict
from app.audit.models import ActorKind
from app.audit.service import record
from app.core.state import Core
from app.ops.passport import checked
from app.passports.models import Passport
from app.passports.store import joined, put, stored, text_of, values_of
from app.projects.models import Project, Server

logger = logging.getLogger(__name__)

CHECK_LOCK = "check_lock"
LOCK_REACHED = "check_lock:lock-reached"


def version_key(version: str) -> tuple[int, ...] | None:
    """``X.Y.Z`` with or without ``v`` as numbers; another form -- None."""
    parts = version.removeprefix("v").split(".")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        return None
    return tuple(int(part) for part in parts)


def pins_of(data: dict[str, object]) -> dict[str, str]:
    """The passport's versions of services, by the service."""
    services = data.get("services")
    found: dict[str, str] = {}
    for stack, pin in (services if isinstance(services, dict) else {}).items():
        if isinstance(pin, dict) and isinstance(pin.get("version"), str):
            found[str(stack)] = str(pin["version"])
    return found


def commits_of(data: dict[str, object]) -> dict[str, str]:
    """DM-375 (the machine's DM-354): the passport's commits of services, by
    the service -- the deploy runs one whatever the lock says, and no lock
    reaches it: never dropped here (``pins_of`` holds the versions alone)."""
    services = data.get("services")
    found: dict[str, str] = {}
    for stack, pin in (services if isinstance(services, dict) else {}).items():
        if isinstance(pin, dict) and isinstance(pin.get("commit"), str):
            found[str(stack)] = str(pin["commit"])
    return found


def reached_of(body: dict[str, object]) -> dict[str, str]:
    """The services whose passport's version the lock reached, as a verdict
    says it: ``report.warnings`` of ``check_lock``, the lock's version."""
    report = body.get("report")
    warnings = report.get("warnings") if isinstance(report, dict) else None
    found: dict[str, str] = {}
    for warning in warnings if isinstance(warnings, list) else []:
        if not isinstance(warning, dict) or warning.get("code") != LOCK_REACHED:
            continue
        service, version = warning.get("service"), warning.get("version")
        if isinstance(service, str) and isinstance(version, str):
            found[service] = version
    return found


def checked_the_lock(body: dict[str, object]) -> bool:
    steps = body.get("steps")
    return isinstance(steps, list) and any(
        isinstance(step, dict) and step.get("name") == CHECK_LOCK for step in steps
    )


async def newest_lock_verdict(
    session: AsyncSession, server_id: uuid.UUID
) -> Verdict | None:
    """The server's newest green and verified verdict whose run checked the
    lock (a deploy, an update): what the lock reached is its word."""
    finished = cast(Verdict.body["finished"].astext, TIMESTAMP(timezone=True))
    rows = await session.scalars(
        select(Verdict)
        .where(
            Verdict.server_id == server_id,
            Verdict.verified.is_(True),
            Verdict.body["result"].astext == "green",
        )
        .order_by(finished.desc(), Verdict.run_id.desc())
    )
    for verdict in rows:
        if checked_the_lock(verdict.body):
            return verdict
    return None


def needless(pins: dict[str, str], reached: dict[str, str]) -> dict[str, str]:
    """The passport's versions the lock reached: at or below its version."""
    found: dict[str, str] = {}
    for stack, version in pins.items():
        lock = reached.get(stack)
        pinned, locked = (
            version_key(version),
            None if lock is None else version_key(lock),
        )
        if pinned is not None and locked is not None and pinned <= locked:
            found[stack] = version
    return found


async def drop_one(
    session: AsyncSession, key: bytes, server_id: uuid.UUID
) -> list[str]:
    """The versions the lock reached, out of the server's passport -- in the
    caller's transaction; the services dropped."""
    project_id = await session.scalar(
        select(Server.project_id).where(Server.id == server_id)
    )
    if project_id is None:
        return []
    await session.scalar(
        select(Project.id).where(Project.id == project_id).with_for_update()
    )
    now = await stored(session, server_id, lock=True)
    if now is None:
        return []
    pins = pins_of(now.plain.data)
    verdict = await newest_lock_verdict(session, server_id) if pins else None
    if verdict is None:
        return []
    gone = needless(pins, reached_of(verdict.body))
    if not gone:
        return []
    whole = joined(now.row.text, await values_of(session, key, server_id))
    services = whole.get("services")
    if not isinstance(services, dict):
        return []
    for stack in gone:
        del services[stack]
    if not services:
        del whole["services"]
    base = now.row.version
    after = checked(text_of({**whole, "version": base + 1}).encode())
    if after.problems:
        logger.warning(
            "a service's version the lock reached stays: the passport is refused",
            extra={"event": "passport.pin_kept", "ctx": {"server_id": str(server_id)}},
        )
        return []
    row = await put(session, key, server_id, whole, actor=None, base=base)
    record(
        session,
        actor_kind=ActorKind.SYSTEM,
        actor_id=None,
        project_id=project_id,
        action="passport.pin_dropped",
        object_kind="server",
        object_id=str(server_id),
        details={
            "services": dict(sorted(gone.items())),
            "run_id": verdict.run_id,
            "version": row.version,
        },
    )
    return sorted(gone)


async def drop_round(core: Core, key: bytes) -> list[uuid.UUID]:
    """Every passport that holds a service's version, read against its
    server's newest verdict; each in its own transaction. The servers whose
    passport changed."""
    async with core.sessions() as session:
        rows = await session.execute(select(Passport.server_id, Passport.text))
        holding = [
            server for server, text in rows.all() if "\nservices:" in f"\n{text}"
        ]
    changed: list[uuid.UUID] = []
    for server_id in holding:
        async with core.sessions() as session, session.begin():
            if await drop_one(session, key, server_id):
                changed.append(server_id)
    return changed
